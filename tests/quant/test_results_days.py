"""Results-day-aware ranges (app/quant/events.py)."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.quant import events
from app.quant.backtest import walk_forward
from app.quant.engine import analyze
from app.quant.features import build_feature_frame
from app.quant.outlook import forecast_one
from tests.helpers import FakeProvider, GOOD_INFO, make_history, with_results_jumps

pytestmark = pytest.mark.quant


@pytest.fixture(scope='module')
def jumpy():
    hist, dates = with_results_jumps(make_history(n=900, seed=11))
    feats = build_feature_frame(hist, None)
    future = (pd.Timestamp(hist.index[-1]) + pd.offsets.BDay(3)).date()
    return hist, feats, dates + [future]


def test_profile_measures_big_results_moves_without_look_ahead(jumpy):
    _, feats, dates = jumpy
    prof = events.build_profile(feats, dates)
    k_all, n_all = events.k_at(prof, len(feats) - 1)
    assert n_all >= 10 and k_all > events.MARKET_K   # 6-sigma jumps -> results days worth many normal days
    k_early, n_early = events.k_at(prof, 100)
    assert n_early < n_all                        # later reactions are not visible at row 100
    k0, n0 = events.k_at(prof, 10)
    assert n0 == 0 and k0 == events.MARKET_K      # no history yet: the NSE-wide value


def test_window_scale_widens_results_windows_only(jumpy):
    _, feats, dates = jumpy
    prof = events.build_profile(feats, dates)
    last = len(feats) - 1
    wide, when = events.window_scale(feats, prof, 5, last)       # the future results date is 3 business days away
    assert wide > 1.3 and when == dates[-1].isoformat()
    quiet, none = events.window_scale(feats, prof, 5, last - 30)  # a past week without results
    assert quiet < 1 and none is None
    assert events.window_scale(feats, prof, 63, last) == (1.0, None)    # long horizons keep the plain width
    assert events.window_scale(feats, None, 5, last) == (1.0, None)     # no calendar, no change
    gap = events.build_profile(feats, dates[:-1])                        # no known date after today
    assert events.window_scale(feats, gap, 5, last) == (1.0, None)


def test_forecast_reports_results_date_and_wider_range(jumpy):
    _, feats, dates = jumpy
    prof = events.build_profile(feats, dates)
    plain, adjusted = forecast_one(feats, 5), forecast_one(feats, 5, results=prof)
    assert adjusted['results_date'] == dates[-1].isoformat()
    assert adjusted['range_68'][1] - adjusted['range_68'][0] > plain['range_68'][1] - plain['range_68'][0]


def test_results_windows_are_better_covered():
    """Plain ranges miss results windows too often; the adjusted ones get close to the 68% target."""
    plain_in, adj_in = [], []
    for seed in range(6):
        hist, dates = with_results_jumps(make_history(n=1100, seed=20 + seed), seed=100 + seed)
        feats = build_feature_frame(hist, None)
        prof = events.build_profile(feats, dates)
        close = feats['close'].to_numpy()
        for t in range(300, len(feats) - 5, 2):
            adj = forecast_one(feats, 5, upto=t, results=prof)
            if not adj['results_date']:
                continue
            plain = forecast_one(feats, 5, upto=t)
            plain_in.append(plain['range_68'][0] <= close[t + 5] <= plain['range_68'][1])
            adj_in.append(adj['range_68'][0] <= close[t + 5] <= adj['range_68'][1])
    assert len(adj_in) > 100
    assert np.mean(plain_in) < 0.6
    assert abs(np.mean(adj_in) - 0.68) < abs(np.mean(plain_in) - 0.68)
    tr = walk_forward(feats, 'short', 21, results=prof)       # the track record runs with the calendar too
    assert tr is not None and 0 < tr['range68_coverage'] <= 1


def test_report_includes_results_calendar():
    hist, dates = with_results_jumps(make_history(n=800, seed=12))
    nxt = date.today() + timedelta(days=4)
    provider = FakeProvider({'JUMP.NS': (hist, GOOD_INFO)}, results={'JUMP.NS': dates + [nxt]})
    r = analyze('JUMP', explain=False, include_backtest=False, provider=provider)
    cal = r['results_calendar']
    assert cal['next_date'] == nxt.isoformat() and cal['days_until'] == 4
    assert cal['typical_results_move'] > cal['normal_two_day_move']
    assert any('results' in line for line in cal['plain'])
    week = next(o for o in r['outlook'] if o['days'] == 5)
    assert week['results_date'] is not None and 'Quarterly results' in week['plain']


def test_report_without_calendar_is_unchanged():
    provider = FakeProvider({'PLAIN.NS': (make_history(seed=3), GOOD_INFO)})
    r = analyze('PLAIN', explain=False, include_backtest=False, provider=provider)
    assert r['results_calendar'] is None
    assert all(o['width_factor'] == 1.0 and o['results_date'] is None for o in r['outlook'])
