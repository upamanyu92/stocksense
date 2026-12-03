"""
Step 2 of the small-cap screener: signal families, each scored 0-100 as a percentile within the survivors.

    earnings      revenue and profit growth (year on year), whether it is accelerating, analyst revisions
    momentum      3- and 6-month return, and 6-month return against the stock's own industry
    accumulation  distance above the 50/200-day averages, delivery % rising, volume breakouts on up days
    flows         mutual fund / FII holding change, promoter buying, block deals   -> no data source yet
    catalysts     order wins, capacity, debt reduction, guidance                   -> no data source yet

A family is only scored when enough of its components exist (``MIN_COMPONENTS``). Families without any data
source are listed so the report can say they were not used, instead of quietly scoring them zero.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

FAMILIES = {
    'earnings': {'name': 'Earnings momentum', 'weight': 0.30, 'available': True},
    'momentum': {'name': 'Price momentum', 'weight': 0.25, 'available': True},
    'accumulation': {'name': 'Accumulation', 'weight': 0.20, 'available': True},
    'flows': {'name': 'Smart-money flow', 'weight': 0.15, 'available': False},
    'catalysts': {'name': 'Catalysts', 'weight': 0.10, 'available': False},
}
COMPONENTS = {
    'earnings': ('revenue_yoy', 'profit_yoy', 'revenue_accel', 'profit_accel', 'revisions'),
    'momentum': ('return_3m', 'return_6m', 'return_6m_vs_industry'),
    'accumulation': ('above_sma50', 'above_sma200', 'delivery_change', 'up_volume_surge'),
}
MIN_COMPONENTS = {'earnings': 2, 'momentum': 2, 'accumulation': 2}
GROWTH_CLIP = (-1.0, 2.0)


def _ok(v: Any) -> bool:
    return v is not None and not (isinstance(v, float) and (math.isnan(v) or math.isinf(v)))


def growth(now: Optional[float], before: Optional[float]) -> Optional[float]:
    """Year-on-year growth, clipped. A swing from loss to profit counts as the top of the range."""
    if not _ok(now) or not _ok(before):
        return None
    if before > 0:
        return float(np.clip(now / before - 1, *GROWTH_CLIP))
    if before <= 0 < now:
        return GROWTH_CLIP[1]
    return None


def earnings_components(financials: Dict[str, Any], info: Dict[str, Any]) -> Dict[str, Optional[float]]:
    q = (financials or {}).get('quarters') or []

    def val(i, key):
        return q[i].get(key) if i < len(q) else None

    out: Dict[str, Optional[float]] = {}
    for key, name in (('revenue', 'revenue'), ('net_income', 'profit')):
        now, prev = growth(val(0, key), val(4, key)), growth(val(1, key), val(5, key))
        out[f'{name}_yoy'] = now
        out[f'{name}_accel'] = now - prev if now is not None and prev is not None else None
    if out['revenue_yoy'] is None and _ok(info.get('revenueGrowth')):
        out['revenue_yoy'] = float(np.clip(info['revenueGrowth'], *GROWTH_CLIP))
    if out['profit_yoy'] is None and _ok(info.get('earningsQuarterlyGrowth')):
        out['profit_yoy'] = float(np.clip(info['earningsQuarterlyGrowth'], *GROWTH_CLIP))
    rev = (financials or {}).get('revisions')
    if rev and (rev.get('up30', 0) + rev.get('down30', 0)) > 0:
        out['revisions'] = (rev['up30'] - rev['down30']) / (rev['up30'] + rev['down30'])
    else:
        out['revisions'] = None
    return out


def price_components(history: pd.DataFrame) -> Dict[str, Optional[float]]:
    close, volume = history['Close'].astype(float), history['Volume'].astype(float)
    n = len(close)
    out: Dict[str, Optional[float]] = {
        'return_3m': float(close.iloc[-1] / close.iloc[-64] - 1) if n > 64 else None,
        'return_6m': float(close.iloc[-1] / close.iloc[-127] - 1) if n > 127 else None,
        'above_sma50': float(close.iloc[-1] / close.tail(50).mean() - 1) if n >= 50 else None,
        'above_sma200': float(close.iloc[-1] / close.tail(200).mean() - 1) if n >= 200 else None,
        'up_volume_surge': None,
    }
    if n >= 70:
        avg50 = volume.rolling(50, min_periods=40).mean().shift(1)
        up = close.diff() > 0
        ratio = (volume / avg50).where(up).tail(20)
        out['up_volume_surge'] = float(ratio.max()) if ratio.notna().any() else 0.0
    return out


def delivery_change(bhav: Optional[pd.DataFrame]) -> Optional[float]:
    """Average delivery % of the last 20 sessions minus the 40 before (percentage points)."""
    if bhav is None or len(bhav) < 40:
        return None
    d = bhav['delivery_pct'].astype(float)
    recent, before = d.tail(20).mean(), d.iloc[-60:-20].mean()
    return float(recent - before) if _ok(recent) and _ok(before) else None


def raw_components(stock: Dict[str, Any]) -> Dict[str, Optional[float]]:
    comps = price_components(stock['history'])
    comps['delivery_change'] = delivery_change(stock.get('bhav'))
    comps.update(earnings_components(stock.get('financials') or {}, stock.get('info') or {}))
    return comps


def add_industry_relative(rows: List[Dict[str, Any]], min_peers: int = 3) -> None:
    """6-month return minus the median of the stock's industry (whole list if the industry is small)."""
    by_ind: Dict[str, List[float]] = {}
    for r in rows:
        v = r['components'].get('return_6m')
        if _ok(v):
            by_ind.setdefault(r.get('industry') or '', []).append(v)
    every = [v for vals in by_ind.values() for v in vals]
    overall = float(np.median(every)) if every else None
    for r in rows:
        v = r['components'].get('return_6m')
        peers = by_ind.get(r.get('industry') or '', [])
        ref = float(np.median(peers)) if len(peers) >= min_peers else overall
        r['components']['return_6m_vs_industry'] = v - ref if _ok(v) and ref is not None else None


def percentile(values: pd.Series) -> pd.Series:
    """0-100 rank among non-missing values (ties share the average rank)."""
    v = values.astype(float)
    n = int(v.notna().sum())
    if n <= 1:
        return v.where(v.isna(), 50.0)
    return (v.rank(method='average') - 1) / (n - 1) * 100


def score_families(rows: List[Dict[str, Any]]) -> None:
    """Adds ``families`` {key: score or None} to each row, in place."""
    if not rows:
        return
    add_industry_relative(rows)
    every = [k for keys in COMPONENTS.values() for k in keys]
    comp = pd.DataFrame([r['components'] for r in rows]).reindex(columns=every).astype(float)
    for fam, keys in COMPONENTS.items():
        pct = pd.DataFrame({k: percentile(comp[k]) for k in keys})
        count = pct.notna().sum(axis=1)
        mean = pct.mean(axis=1).where(count >= MIN_COMPONENTS[fam])
        final = percentile(mean)
        for i, r in enumerate(rows):
            r.setdefault('families', {})[fam] = None if pd.isna(final.iloc[i]) else round(float(final.iloc[i]), 1)
