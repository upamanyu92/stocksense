"""
Calibration constants measured from data — regenerate with
``python -m scripts.calibrate_engine``.

Study (run 2026-12-03): 50 NSE stocks (NIFTY 50 names plus liquid mid/small
caps), daily prices Dec 2016 - Nov 2026, a sample every 5 trading days after
a 1-year warm-up: ~21,800 observations.

Findings that shaped the engine:
  * Range widths: standardized h-day moves are fat-tailed, so plain normal
    bands are wrong (too wide for 1 day, too narrow at the 90% level for
    long horizons). Bands from the quantiles below, fitted on 25 stocks and
    tested on the other 25, covered 67-69% (target 68%) and 90-91% (target 90%).
  * Direction: price-only signals (trend, momentum) had no reliable
    predictive power for 1-6 month returns of single stocks (rank IC
    0.01-0.04, not significant). Trend-state probabilities did no better
    than the plain base rate, so the app reports the base rate.
  * Risk: the stability pillar strongly predicted next-quarter volatility
    (Spearman -0.56; lowest-stability fifth averaged 43% annual volatility
    over the next 63 days vs 23% for the highest fifth).
  * Results days (study 2026-12-03, fitted 2017-2021, scored 2022-2026): plain
    1-week ranges caught only 50% / 75% of windows holding a quarterly results
    announcement. Widening by each stock's own past results moves
    (``events.py``) brought that to 62% / 87% with quiet weeks still at
    67% / 90%. India VIX scaling and market-regime direction signals were tested
    too and added nothing.
  * Caveat: the sample is today's survivors, which flatters returns; the
    up-probabilities below include a small haircut for that.
"""

STUDY = {
    'date': '2026-12-03',
    'stocks': 50,
    'period': 'Dec 2016 - Nov 2026',
    'observations': 21803,
    'range68_out_of_sample': [0.67, 0.69],
    'range90_out_of_sample': [0.90, 0.91],
    'direction_rank_ic': [0.01, 0.04],
    'stability_vs_future_vol_spearman': -0.56,
    'low_vs_high_stability_future_vol': [0.43, 0.23],
    'results_week_coverage_before': [0.50, 0.75],
    'results_week_coverage_after': [0.62, 0.87],
    'stocks_calibrated_in_results_weeks': [0.38, 0.74],
}

# Quantiles (5%, 16%, 50%, 84%, 95%) of  (log return over h days - drift*h) / (sigma_d * sqrt(h))
Z_QUANTILES = {
    1: (-1.529, -0.832, -0.004, 0.865, 1.609),
    5: (-1.635, -0.886, 0.008, 0.917, 1.647),
    21: (-1.709, -0.945, 0.029, 0.987, 1.666),
    63: (-1.760, -0.956, 0.050, 0.996, 1.674),
    126: (-1.755, -0.980, 0.049, 0.981, 1.755),
    252: (-1.809, -0.945, 0.071, 1.051, 1.873),
}

# Share of observations where the price was higher h days later, minus a
# survivorship haircut that grows with the horizon.
P_UP = {1: 0.505, 5: 0.52, 21: 0.55, 63: 0.58, 126: 0.62, 252: 0.66}

# Decile breakpoints (0%,10%,...,100%) of raw pillar scores in the study, used
# to re-centre pillars so 50 means "typical for an NSE stock".
PILLAR_DECILES = {
    'trend': (0.0, 16.2, 31.1, 45.4, 57.7, 67.5, 76.1, 83.7, 90.2, 96.1, 100.0),
    'momentum': (0.0, 16.6, 29.4, 39.3, 48.0, 56.4, 64.7, 73.4, 82.6, 93.8, 100.0),
    'stability': (0.0, 32.9, 47.7, 58.4, 65.7, 71.1, 76.0, 81.1, 85.9, 91.3, 100.0),
}


def _interp_table(table: dict, h: int):
    """Linear interpolation in log(h) between the calibrated horizons."""
    import math
    keys = sorted(table)
    if h <= keys[0]:
        return table[keys[0]]
    if h >= keys[-1]:
        return table[keys[-1]]
    for lo, hi in zip(keys, keys[1:]):
        if lo <= h <= hi:
            w = (math.log(h) - math.log(lo)) / (math.log(hi) - math.log(lo))
            a, b = table[lo], table[hi]
            if isinstance(a, tuple):
                return tuple(x + w * (y - x) for x, y in zip(a, b))
            return a + w * (b - a)
    return table[keys[-1]]


def z_quantiles(h: int):
    return _interp_table(Z_QUANTILES, h)


def p_up(h: int) -> float:
    return _interp_table(P_UP, h)


def percentile_score(pillar: str, raw):
    """Map a raw pillar score to its percentile (0-100) among NSE observations."""
    if raw is None:
        return None
    import numpy as np
    breaks = PILLAR_DECILES[pillar]
    return float(np.interp(raw, breaks, [i * 10 for i in range(11)]))
