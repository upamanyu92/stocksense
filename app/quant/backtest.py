"""
Walk-forward track record on *this* stock: "how well did the method do here?"

At many past dates we pretend it is that day, build the outlook and the
price-only score from data available *then*, and compare with what really
happened ``h`` trading days later. Nothing from the future is used.

What we check (in order of importance):
  1. Range coverage — did the 68% / 90% ranges catch the real price about
     68% / 90% of the time? This is the main accuracy claim of the app.
  2. Risk — was the predicted typical daily move close to the real one?
  3. Signals — when price signals were positive, how often was the stock
     higher? Shown for learning; our 50-stock study found no reliable edge.

Fundamentals are excluded: free data only has today's values, and using
them for past dates would be look-ahead cheating.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

from app.quant.events import ResultsProfile
from app.quant.outlook import forecast_one
from app.quant.scoring import technical_score

POSITIVE_CUTOFF = 58
WARMUP = 260   # need ~1 year for the 200-day average and yearly volatility


def walk_forward(features: pd.DataFrame, horizon: str, h: int, step: int = 5,
                 results: Optional[ResultsProfile] = None) -> Optional[Dict[str, Any]]:
    close = features['close'].to_numpy(dtype=float)
    logr = np.diff(np.log(close), prepend=np.nan)
    last = len(features) - 1 - h
    if last - WARMUP < step * 10:
        return None

    rows = []
    for t in range(WARMUP, last + 1, step):
        fc = forecast_one(features, h, upto=t, results=results)
        score = technical_score(features.iloc[t], horizon)
        if fc is None:
            continue
        future = close[t + h]
        realized = float(np.nanstd(logr[t + 1: t + h + 1])) if h > 1 else abs(logr[t + 1])
        rows.append({
            'date': features.index[t],
            'score': score,
            'ret': future / close[t] - 1,
            'in68': fc['range_68'][0] <= future <= fc['range_68'][1],
            'in90': fc['range_90'][0] <= future <= fc['range_90'][1],
            'pred_move': fc['typical_daily_move'],
            'real_move': realized,
        })
    if len(rows) < 10:
        return None

    df = pd.DataFrame(rows)
    up = df['ret'] > 0
    pos = df[df['score'].notna() & (df['score'] >= POSITIVE_CUTOFF)]
    risk_ratio = float(df['real_move'].mean() / df['pred_move'].mean()) if df['pred_move'].mean() > 0 else None

    result = {
        'horizon_days': h,
        'samples': int(len(df)),
        'independent_samples': int(max(1, len(df) * step / h)),
        'period_start': df['date'].iloc[0].strftime('%Y-%m-%d'),
        'period_end': df['date'].iloc[-1].strftime('%Y-%m-%d'),
        'range68_coverage': round(float(df['in68'].mean()), 3),
        'range90_coverage': round(float(df['in90'].mean()), 3),
        'predicted_daily_move': round(float(df['pred_move'].mean()), 5),
        'actual_daily_move': round(float(df['real_move'].mean()), 5),
        'risk_ratio': None if risk_ratio is None or math.isnan(risk_ratio) else round(risk_ratio, 3),
        'base_rate_up': round(float(up.mean()), 3),
        'positive_signals': int(len(pos)),
        'positive_hit_rate': round(float((pos['ret'] > 0).mean()), 3) if len(pos) else None,
    }
    result['reliability'] = _reliability(result)
    result['plain'] = _plain(result)
    return result


def _reliability(r: Dict[str, Any]) -> str:
    """How well the ranges and risk estimate have held up on this stock."""
    if r['independent_samples'] < 6:
        return 'low'
    miss68 = abs(r['range68_coverage'] - 0.68)
    miss90 = abs(r['range90_coverage'] - 0.90)
    risk_off = abs((r['risk_ratio'] or 1) - 1)
    if miss68 <= 0.10 and miss90 <= 0.07 and risk_off <= 0.25:
        return 'high'
    if miss68 <= 0.18 and miss90 <= 0.15 and risk_off <= 0.5:
        return 'medium'
    return 'low'


def _days_label(h: int) -> str:
    return {21: '1 month', 63: '3 months', 126: '6 months'}.get(h, f'{h} trading days')


def _days_adj(h: int) -> str:
    return {21: '1-month', 63: '3-month', 126: '6-month'}.get(h, f'{h}-day')


def _plain(r: Dict[str, Any]) -> list:
    label = _days_label(r['horizon_days'])
    lines = [
        f"Our {_days_adj(r['horizon_days'])} \"likely range\" (meant to catch the price 2 out of 3 times) caught it "
        f"{r['range68_coverage'] * 100:.0f}% of the time on this stock; the wide range (meant for 9 out of 10) "
        f"caught it {r['range90_coverage'] * 100:.0f}% of the time.",
        f"We expected a typical daily move of {r['predicted_daily_move'] * 100:.1f}%; the real typical move was "
        f"{r['actual_daily_move'] * 100:.1f}%.",
    ]
    if r['positive_hit_rate'] is not None and r['positive_signals'] >= 5:
        lines.append(
            f"When price signals looked positive, the stock was higher {label} later "
            f"{r['positive_hit_rate'] * 100:.0f}% of the time, vs {r['base_rate_up'] * 100:.0f}% on all days tested. "
            f"Across 50 NSE stocks this kind of signal did not reliably predict direction."
        )
    lines.append(
        f"Tested on {r['samples']} past dates from {r['period_start']} to {r['period_end']} "
        f"(about {r['independent_samples']} non-overlapping periods — fewer periods means less certainty)."
    )
    return lines
