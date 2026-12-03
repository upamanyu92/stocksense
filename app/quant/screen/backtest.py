"""
Does the screen beat picking at random? A price-only walk-forward check (plan section 12, screener gate).

At each rebalance date, using only prices up to that day:
    1. apply the liquidity and pump filters,
    2. score the price families (momentum, accumulation without delivery %),
    3. keep stocks where both agree, take the top N by composite,
    4. compare their next-``hold``-day return with thousands of random N-stock baskets from the same survivors.

Limits, stated in every result: fundamentals and delivery % are left out (yfinance has no point-in-time history
for them), and the universe is today's index list, so stocks that dropped out are missing (survivorship bias).
Comparing against random baskets from the same list removes part, not all, of that bias. Costs are not
subtracted: both baskets turn over fully each period, so they would pay about the same.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from app.quant.screen import families as fam
from app.quant.screen.filters import Thresholds
from app.quant.screen.rank import AGREE, VETO

WEIGHTS = {'momentum': fam.FAMILIES['momentum']['weight'], 'accumulation': fam.FAMILIES['accumulation']['weight']}


def _panel(histories: Dict[str, pd.DataFrame], col: str) -> pd.DataFrame:
    return pd.DataFrame({s: h[col].astype(float) for s, h in histories.items() if len(h)}).sort_index()


def _pct(df: pd.DataFrame) -> pd.DataFrame:
    return df.apply(fam.percentile)


def _scores_at(close: pd.DataFrame, volume: pd.DataFrame, t: int, industries: Dict[str, str],
               th: Thresholds) -> Optional[pd.DataFrame]:
    c, v = close.iloc[:t + 1], volume.iloc[:t + 1]
    last = c.iloc[-1]
    ok = last.notna() & c.iloc[-127].notna() & c.iloc[-200:].notna().sum().ge(190)
    tv = c * v
    med20, med126 = tv.tail(20).median(), tv.tail(126).median()
    ok &= med20 >= th.position_inr / th.max_share_of_traded_value
    r20 = last / c.iloc[-21] - 1
    ok &= ~((r20 >= th.pump_rise) & (med20 < med126))
    syms = ok[ok].index
    if len(syms) < 30:
        return None
    r63 = (last / c.iloc[-64] - 1)[syms]
    r126 = (last / c.iloc[-127] - 1)[syms]
    ind = pd.Series({s: industries.get(s, '') for s in syms})
    ind_median = r126.groupby(ind).transform(lambda x: x.median() if len(x) >= 3 else np.nan).fillna(r126.median())
    avg50 = v[syms].rolling(50, min_periods=40).mean().shift(1)
    up = c[syms].diff() > 0
    surge = (v[syms] / avg50).where(up).tail(20).max().fillna(0)
    comps = pd.DataFrame({
        'return_3m': r63, 'return_6m': r126, 'return_6m_vs_industry': r126 - ind_median,
        'above_sma50': last[syms] / c[syms].tail(50).mean() - 1,
        'above_sma200': last[syms] / c[syms].tail(200).mean() - 1,
        'up_volume_surge': surge,
    })
    out = pd.DataFrame(index=syms)
    for family, keys in (('momentum', ('return_3m', 'return_6m', 'return_6m_vs_industry')),
                         ('accumulation', ('above_sma50', 'above_sma200', 'up_volume_surge'))):
        p = _pct(comps[list(keys)])
        out[family] = fam.percentile(p.mean(axis=1).where(p.notna().sum(axis=1) >= 2))
    out['composite'] = sum(out[k] * w for k, w in WEIGHTS.items()) / sum(WEIGHTS.values())
    out['kept'] = (out[list(WEIGHTS)] >= AGREE).all(axis=1) & (out[list(WEIGHTS)] >= VETO).all(axis=1)
    return out


def run(histories: Dict[str, pd.DataFrame], industries: Dict[str, str], th: Thresholds = Thresholds(),
        top_n: int = 20, hold: int = 63, warmup: int = 260, n_random: int = 2000, seed: int = 0) -> Optional[Dict[str, Any]]:
    close = _panel(histories, 'Close')
    volume = _panel(histories, 'Volume').reindex(close.index)
    close = close.ffill(limit=3)
    rng = np.random.default_rng(seed)
    periods: List[Dict[str, Any]] = []
    for t in range(warmup, len(close) - hold, hold):
        scores = _scores_at(close, volume, t, industries, th)
        if scores is None:
            continue
        fwd = (close.iloc[t + hold] / close.iloc[t] - 1)[scores.index].dropna()
        pool = fwd.index
        top = scores.loc[scores['kept'] & scores.index.isin(pool)].sort_values('composite', ascending=False).head(top_n)
        if len(top) < 5:
            continue
        k = len(top)
        values = fwd.to_numpy()
        picks = np.array([rng.choice(len(values), size=k, replace=False) for _ in range(n_random)])
        random_means = values[picks].mean(axis=1)
        top_ret = float(fwd[top.index].mean())
        periods.append({
            'start': close.index[t].strftime('%Y-%m-%d'), 'end': close.index[t + hold].strftime('%Y-%m-%d'),
            'eligible': int(len(pool)), 'picked': k, 'top_return': round(top_ret, 4),
            'random_mean': round(float(random_means.mean()), 4),
            'beat_share_of_random': round(float((random_means < top_ret).mean()), 3),
        })
    if len(periods) < 3:
        return None
    excess = np.array([p['top_return'] - p['random_mean'] for p in periods])
    boot = np.array([rng.choice(excess, size=len(excess), replace=True).mean() for _ in range(5000)])
    lo, hi = np.percentile(boot, [2.5, 97.5])
    beat = sum(p['beat_share_of_random'] > 0.5 for p in periods)
    if lo > 0:
        verdict = 'The top picks beat random baskets from the same list, and the margin is larger than chance alone explains.'
    elif hi < 0:
        verdict = 'The top picks did worse than random baskets from the same list.'
    else:
        verdict = ('No clear edge: the difference from random baskets is within what chance alone produces '
                   'over this many periods.')
    return {
        'hold_days': hold, 'periods': periods, 'period_count': len(periods),
        'mean_excess_vs_random': round(float(excess.mean()), 4),
        'excess_95ci': [round(float(lo), 4), round(float(hi), 4)],
        'periods_beating_random_median': beat,
        'verdict': verdict,
        'limits': ['Price families only: no fundamentals or delivery %, which have no point-in-time history here.',
                   "Universe is today's index list, so stocks that left it are missing (survivorship bias).",
                   'Costs not subtracted: both the picks and the random baskets turn over fully each period.',
                   f'{len(periods)} non-overlapping periods is a small sample; the interval shows how uncertain it is.'],
    }
