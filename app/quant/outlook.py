"""
Probabilistic price outlook — ranges, not a single "target price".

  * Today's risk ``sigma_d`` = half fast EWMA volatility + half 1-year volatility.
  * Centre = mostly the long-run Indian equity drift (~11%/yr) with a small
    pull toward the stock's own 2-year trend (past returns predict future
    returns poorly, so they get little weight).
  * Band widths come from calibrated quantiles of real NSE moves
    (``calibration.Z_QUANTILES``), which capture fat tails. Out of sample
    they covered 67-69% / 90-91% for the 68% / 90% bands.
  * Ranges that contain a quarterly results day are widened by how much this
    stock has moved on past results (``events``); results weeks were the
    main place the plain ranges fell short.
  * "Chance of being higher" is the measured base rate for NSE stocks over
    that horizon. Our study found no price pattern that reliably beats it,
    so we do not pretend to know more for a single stock.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import pandas as pd

from app.quant import calibration, events

MARKET_DRIFT_ANNUAL = 0.11
OWN_DRIFT_WEIGHT = 0.2

OUTLOOK_HORIZONS = [(5, '1 week'), (21, '1 month'), (63, '3 months'), (252, '1 year')]


def daily_sigma(features: pd.DataFrame, upto: int) -> Optional[float]:
    v = features['sigma_d'].iloc[upto] if 'sigma_d' in features else None
    if v is None or pd.isna(v) or v <= 0:
        return None
    return float(v)


def daily_drift(features: pd.DataFrame, upto: int) -> float:
    prior = math.log(1 + MARKET_DRIFT_ANNUAL) / 252
    close = features['close'].iloc[: upto + 1]
    if len(close) > 260:
        start = max(0, len(close) - 504)
        own = math.log(close.iloc[-1] / close.iloc[start]) / (len(close) - 1 - start)
        own = max(min(own, math.log(1.4) / 252), math.log(0.6) / 252)   # clip to -40%..+40% a year
        return (1 - OWN_DRIFT_WEIGHT) * prior + OWN_DRIFT_WEIGHT * own
    return prior


def forecast_one(features: pd.DataFrame, h: int, upto: Optional[int] = None,
                 results: Optional[events.ResultsProfile] = None) -> Optional[Dict[str, Any]]:
    """Distribution of the price ``h`` trading days after index ``upto`` (default: last row)."""
    upto = len(features) - 1 if upto is None else upto
    sigma = daily_sigma(features, upto)
    if not sigma:
        return None
    price = float(features['close'].iloc[upto])
    mu = daily_drift(features, upto) * h
    scale, results_date = events.window_scale(features, results, h, upto)
    sd = sigma * math.sqrt(h) * scale
    q05, q16, q50, q84, q95 = (mu + sd * z for z in calibration.z_quantiles(h))
    return {
        'days': h,
        'price_now': price,
        'median_price': price * math.exp(q50),
        'range_68': [price * math.exp(q16), price * math.exp(q84)],
        'range_90': [price * math.exp(q05), price * math.exp(q95)],
        'typical_daily_move': sigma,
        'results_date': results_date,
        'width_factor': scale,
        'prob_up': calibration.p_up(h),
        'prob_up_basis': 'base rate for NSE stocks over this horizon',
    }


def _fmt_inr(v: float) -> str:
    return f'₹{v:,.0f}' if v >= 100 else f'₹{v:,.2f}'


def describe(fc: Dict[str, Any], label: str) -> str:
    lo, hi = fc['range_68']
    lo90, hi90 = fc['range_90']
    return (f'In about {label}, the price will most likely be between {_fmt_inr(lo)} and {_fmt_inr(hi)} '
            f'(about 2 out of 3 times). There is roughly a 1 in 10 chance it ends up outside '
            f'{_fmt_inr(lo90)}–{_fmt_inr(hi90)}.'
            + (' Quarterly results are due in this period, so the range is wider than usual.' if fc.get('results_date') else ''))


def build_outlook(features: pd.DataFrame, horizons: Optional[List[tuple]] = None,
                  results: Optional[events.ResultsProfile] = None) -> List[Dict[str, Any]]:
    out = []
    if len(features) < 60:
        return out
    for h, label in horizons or OUTLOOK_HORIZONS:
        fc = forecast_one(features, h, results=results)
        if not fc:
            continue
        fc['label'] = label
        fc['plain'] = describe(fc, label)
        fc['median_price'] = round(fc['median_price'], 2)
        fc['range_68'] = [round(v, 2) for v in fc['range_68']]
        fc['range_90'] = [round(v, 2) for v in fc['range_90']]
        fc['prob_up'] = round(fc['prob_up'], 3)
        fc['typical_daily_move'] = round(fc['typical_daily_move'], 5)
        fc['width_factor'] = round(fc['width_factor'], 3)
        out.append(fc)
    return out
