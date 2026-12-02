"""
Quarterly results days, the most predictable source of big single-stock moves.

Study (50 NSE stocks, fitted 2017-2021, scored 2022-2026; see docs/prediction-confidence.md):
plain ranges caught only 50% / 75% of 1-week windows that contained a results announcement (target 68% / 90%).

Model: a window of h trading days containing n results days has variance (h + n*k) * sigma_d^2, where k is
the extra movement a results day adds, in "normal days". k comes from the stock's own earlier results (the
2-day move around each announcement), shrunk toward the NSE-wide value when there are few. sigma_d already
includes about 4 results days a year, so every window is divided by sqrt(1 + 4k/252). That leaves long
horizons, which always contain results, unchanged. After this, results weeks covered 62% / 87%, and the
share of stocks within 15 points of target in results weeks rose from 38% to 74%.

Only past announcements are used for k at any date, so there is no look-ahead. Windows whose results dates
are unknown keep the plain width.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

MARKET_K = 4.9          # extra variance of a results day, in normal trading days, across the study's stocks
SHRINK_EVENTS = 6       # past results needed before a stock's own k gets as much weight as MARKET_K
RESULTS_PER_YEAR = 4
MAX_HORIZON = 42        # beyond ~2 months every window holds results anyway; the plain width already fits


@dataclass
class ResultsProfile:
    dates: np.ndarray             # announcement dates, datetime64[D], sorted
    done_pos: np.ndarray          # row of the first close after each measured reaction
    k_each: np.ndarray            # extra variance of each measured reaction (normal days)
    move_each: np.ndarray         # absolute 2-day move around each announcement (fraction)


def _day(v) -> np.datetime64:
    return np.datetime64(pd.Timestamp(v).date(), 'D')


def build_profile(features: pd.DataFrame, results_dates: Iterable[date]) -> Optional[ResultsProfile]:
    dates = np.array(sorted({_day(d) for d in results_dates or []}), dtype='datetime64[D]')
    if len(dates) == 0 or len(features) < 3:
        return None
    days = features.index.values.astype('datetime64[D]')
    logc = np.log(features['close'].to_numpy(dtype=float))
    sig = features['sigma_d'].to_numpy(dtype=float)
    done, ks, moves = [], [], []
    for d in dates:
        i = int(np.searchsorted(days, d))          # first trading day on or after the announcement
        if i < 1 or i + 1 >= len(days) or not np.isfinite(sig[i - 1]) or sig[i - 1] <= 0:
            continue
        r = logc[i + 1] - logc[i - 1]               # covers announcements during and after market hours
        done.append(i + 1)
        ks.append(r * r / sig[i - 1] ** 2 - 2)
        moves.append(abs(math.expm1(r)))
    return ResultsProfile(dates, np.array(done, dtype=int), np.array(ks), np.array(moves))


def k_at(profile: Optional[ResultsProfile], upto: int) -> Tuple[float, int]:
    """This stock's results-day extra variance using only reactions finished by row ``upto``."""
    if profile is None:
        return MARKET_K, 0
    known = profile.done_pos <= upto
    n = int(known.sum())
    return (float(profile.k_each[known].sum()) + SHRINK_EVENTS * MARKET_K) / (n + SHRINK_EVENTS), n


def window_end(features: pd.DataFrame, upto: int, h: int) -> np.datetime64:
    """Last trading day of the window [upto, upto+h-1]; business days stand in for the future."""
    if upto + h - 1 < len(features):
        return _day(features.index[upto + h - 1])
    return _day(pd.Timestamp(features.index[upto]) + pd.offsets.BDay(h - 1))


def window_scale(features: pd.DataFrame, profile: Optional[ResultsProfile], h: int,
                 upto: int) -> Tuple[float, Optional[str]]:
    """Multiplier for the range width over the next ``h`` days, and the results date inside it (if any)."""
    if profile is None or h > MAX_HORIZON:
        return 1.0, None
    start, end = _day(features.index[upto]), window_end(features, upto, h)
    inside = profile.dates[(profile.dates >= start) & (profile.dates <= end)]
    if not len(inside) and (profile.dates[0] > start or profile.dates[-1] < end):
        return 1.0, None                            # can't tell whether results fall here: keep the plain width
    k = max(k_at(profile, upto)[0], 0.0)
    scale = math.sqrt((h + len(inside) * k) / h) / math.sqrt(1 + RESULTS_PER_YEAR * k / 252)
    return scale, (str(inside[0]) if len(inside) else None)


def summary(features: pd.DataFrame, profile: Optional[ResultsProfile], today: Optional[date] = None) -> Optional[Dict[str, Any]]:
    """Plain-language results calendar for the report card."""
    if profile is None:
        return None
    today = today or date.today()
    upcoming = profile.dates[profile.dates >= np.datetime64(today, 'D')]
    k, n = k_at(profile, len(features) - 1)
    sigma = features['sigma_d'].iloc[-1]
    normal_2d = float(math.expm1(sigma * math.sqrt(2))) if pd.notna(sigma) else None
    typical = float(np.median(profile.move_each[-12:])) if len(profile.move_each) else None
    nxt = pd.Timestamp(upcoming[0]).date() if len(upcoming) else None
    out = {
        'next_date': nxt.isoformat() if nxt else None,
        'days_until': (nxt - today).days if nxt else None,
        'past_results_measured': n,
        'typical_results_move': None if typical is None else round(typical, 4),
        'normal_two_day_move': None if normal_2d is None else round(normal_2d, 4),
        'extra_variance_days': round(k, 2),
        'results_week_wider_by': round(math.sqrt((5 + max(k, 0.0)) / 5) - 1, 3),
    }
    lines: List[str] = []
    if nxt:
        lines.append(f'The next quarterly results are expected on or around {nxt.strftime("%d %b %Y")}.')
    else:
        lines.append('No upcoming results date has been announced yet.')
    if typical is not None and n >= 4:
        lines.append(f'Over its last {min(n, 12)} results, the price usually moved about {typical * 100:.1f}% '
                     f'(up or down) in the two days around the announcement'
                     + (f', vs about {normal_2d * 100:.1f}% in two normal days.' if normal_2d else '.'))
        if normal_2d and typical < normal_2d:
            lines.append('Most of its results passed quietly, but the occasional big surprise still makes results '
                         'weeks riskier than normal weeks.')
    week_wider = math.sqrt((5 + max(k, 0.0)) / 5) - 1
    lines.append(f'So a 1-week range that includes results is about {week_wider * 100:.0f}% wider than one without; '
                 'ranges without results are slightly narrower.')
    out['plain'] = lines
    return out
