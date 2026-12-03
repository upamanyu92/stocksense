"""
Steps 3 and 4 of the small-cap screener: keep stocks where independent families agree, rank them, and attach
an invalidation (stop) level and gap risk to each.

    agree            family score >= AGREE (60)
    keep             at least min(3, families with data) agree, none below VETO (20), and 3+ families scored
    composite        family scores weighted by FAMILIES weights, re-normalised over the families that exist
    stop             price x exp(-K x daily volatility x sqrt(HORIZON)): the lower triple barrier (plan section 5)
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import pandas as pd

from app.quant import indicators
from app.quant.screen.families import FAMILIES

AGREE = 60.0
VETO = 20.0
MIN_FAMILIES = 3
STOP_K = 1.5
STOP_HORIZON = 20


def composite(families: Dict[str, Optional[float]]) -> Optional[float]:
    used = {k: v for k, v in families.items() if v is not None}
    total = sum(FAMILIES[k]['weight'] for k in used)
    if not used or total == 0:
        return None
    return round(sum(FAMILIES[k]['weight'] * v for k, v in used.items()) / total, 1)


def judge(families: Dict[str, Optional[float]]) -> Dict[str, Any]:
    scored = {k: v for k, v in families.items() if v is not None}
    agree = [k for k, v in scored.items() if v >= AGREE]
    weak = [k for k, v in scored.items() if v < VETO]
    need = min(MIN_FAMILIES, len(scored))
    reasons = []
    if len(scored) < MIN_FAMILIES:
        reasons.append(f'only {len(scored)} families had enough data')
    if len(agree) < need:
        reasons.append(f'{len(agree)} of {len(scored)} families agree (need {need})')
    if weak:
        reasons.append('weak ' + ', '.join(FAMILIES[k]['name'].lower() for k in weak))
    return {'agree': agree, 'kept': not reasons, 'reasons': reasons, 'composite': composite(families)}


def stop_and_gaps(history: pd.DataFrame) -> Dict[str, Optional[float]]:
    close = history['Close'].astype(float)
    sigma = indicators.ewma_vol(close).iloc[-1]
    price = float(close.iloc[-1])
    out: Dict[str, Optional[float]] = {'price': round(price, 2), 'stop': None, 'stop_distance': None,
                                       'worst_gap': None, 'worst_week': None}
    if sigma is not None and not math.isnan(sigma):
        stop = price * math.exp(-STOP_K * sigma * math.sqrt(STOP_HORIZON))
        out['stop'] = round(stop, 2)
        out['stop_distance'] = round(1 - stop / price, 4)
    recent = history.tail(756)
    if 'Open' in recent and len(recent) > 1:
        gaps = recent['Open'] / recent['Close'].shift(1) - 1
        out['worst_gap'] = round(float(gaps.min()), 4) if gaps.notna().any() else None
    week = recent['Close'] / recent['Close'].shift(5) - 1
    out['worst_week'] = round(float(week.min()), 4) if week.notna().any() else None
    return out


def rank(rows: List[Dict[str, Any]], top_n: int = 20) -> Dict[str, List[Dict[str, Any]]]:
    """Splits scored rows into ``top`` (kept, best composite first) and ``near_misses``."""
    for r in rows:
        r['judgement'] = judge(r['families'])
    def key(r):
        liq = r.get('traded_value') or 0
        return (-(r['judgement']['composite'] or -1), -liq)
    kept = sorted([r for r in rows if r['judgement']['kept']], key=key)
    missed = sorted([r for r in rows if not r['judgement']['kept'] and r['judgement']['composite'] is not None], key=key)
    return {'top': kept[:top_n], 'also_kept': kept[top_n:], 'near_misses': missed[:10]}
