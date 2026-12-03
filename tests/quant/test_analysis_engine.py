import math

import numpy as np
import pandas as pd
import pytest

from app.quant import calibration, outlook, scoring
from app.quant.backtest import walk_forward
from app.quant.engine import analyze, quick_forecast
from app.quant.features import build_feature_frame
from app.quant.market_data import MarketDataError, resolve_symbol
from tests.helpers import FakeRunner, default_provider, fake_cli, make_history


@pytest.fixture()
def provider():
    return default_provider()


def test_symbol_resolution_defaults_to_nse():
    assert resolve_symbol(' reliance ') == 'RELIANCE.NS'
    assert resolve_symbol('TCS.BO') == 'TCS.BO'
    with pytest.raises(MarketDataError):
        resolve_symbol('  ')


def test_report_shape_and_score_ranges(provider):
    r = analyze('GOOD', provider=provider)
    assert r['symbol'] == 'GOOD.NS' and r['name'] == 'Steady Growth Ltd'
    assert [p['key'] for p in r['pillars']] == ['trend', 'momentum', 'stability', 'quality', 'valuation', 'liquidity']
    for p in r['pillars']:
        assert p['score'] is None or 0 <= p['score'] <= 100
        assert p['signals'], f"{p['key']} should explain itself"
    assert abs(sum(p['weight'] for p in r['pillars']) - 1) < 1e-6
    assert 0 <= r['score']['value'] <= 100
    assert r['data_coverage'] == 1.0
    assert r['explanation']['source'] == 'template'
    assert 'not investment advice' in r['disclaimer']
    assert r['glossary'] and r['how_we_know']['plain']


def test_good_company_beats_shaky_penny_stock(provider):
    good = analyze('GOOD', provider=provider)
    bad = analyze('PENNY', provider=provider)
    assert good['score']['value'] > bad['score']['value']
    titles = {f['title'] for f in bad['red_flags']}
    assert {'Loss-making', 'Hard to sell'} <= titles
    assert bad['score']['label'] in ('Looks weak', 'High risk', 'Mixed signals')
    assert bad['risk']['level'] in ('High', 'Very high')


def test_serious_flag_caps_verdict():
    v = scoring.verdict(80, has_serious_flag=True)
    assert v['label'] == 'Mixed signals' and v['capped_by_red_flags'] and v['value'] == 80
    assert scoring.verdict(80, has_serious_flag=False)['label'] == 'Looks strong'


def test_horizon_changes_weights(provider):
    short = analyze('GOOD', horizon='short', provider=provider, include_backtest=False)
    long_ = analyze('GOOD', horizon='long', provider=provider, include_backtest=False)

    def w(r, k):
        return next(p['weight'] for p in r['pillars'] if p['key'] == k)
    assert w(short, 'momentum') > w(long_, 'momentum')
    assert w(long_, 'quality') > w(short, 'quality')
    with pytest.raises(ValueError):
        analyze('GOOD', horizon='forever', provider=provider)


def test_short_history_is_flagged_and_still_scored(provider):
    r = analyze('NEWCO', provider=provider)
    assert any(f['title'] == 'Short history' for f in r['red_flags'])
    assert r['track_record'] is None   # not enough history to test honestly
    assert r['data_coverage'] < 1


def test_unknown_symbol_raises(provider):
    with pytest.raises(MarketDataError):
        analyze('NOPE', provider=provider)


def test_financial_companies_are_not_penalised_for_debt():
    info = {'sector': 'Financial Services', 'returnOnEquity': 0.16, 'debtToEquity': 900.0,
            'profitMargins': 0.2, 'earningsGrowth': 0.1}
    bank = scoring.score_quality(info)
    assert bank.metrics['debt_to_equity'] is None
    nonbank = scoring.score_quality({**info, 'sector': 'Industrials'})
    assert bank.score > nonbank.score


def test_loss_making_valuation_is_low():
    assert scoring.score_valuation({'trailingEps': -1.0, 'trailingPE': None}).score <= 20


def test_outlook_ranges_are_nested_and_widen_with_time():
    f = build_feature_frame(make_history(seed=7))
    rows = outlook.build_outlook(f)
    assert [r['days'] for r in rows] == [5, 21, 63, 252]
    prev_width = 0
    for r in rows:
        lo90, hi90 = r['range_90']
        lo68, hi68 = r['range_68']
        assert lo90 < lo68 < r['median_price'] < hi68 < hi90
        width = hi90 / lo90
        assert width > prev_width
        prev_width = width
        assert 0.5 <= r['prob_up'] <= 0.7
        assert '2 out of 3' in r['plain']


def test_calibration_tables_interpolate_monotonically():
    assert calibration.p_up(1) < calibration.p_up(21) < calibration.p_up(252)
    q = calibration.z_quantiles(40)
    assert q[0] < q[1] < q[2] < q[3] < q[4]
    assert calibration.percentile_score('trend', 67.5) == pytest.approx(50.0)


def test_features_are_causal():
    """Values on day t must not change when future days are added (no look-ahead)."""
    hist = make_history(n=700, seed=11)
    full = build_feature_frame(hist)
    cut = build_feature_frame(hist.iloc[:500])
    cols = ['sma50', 'sma200', 'r126', 'vol252', 'sigma_d', 'mdd252', 'rsi14', 'm6']
    pd.testing.assert_frame_equal(full[cols].iloc[:500], cut[cols], check_exact=False, rtol=1e-9)


def test_ranges_are_calibrated_on_random_walks():
    """On data that matches the model's assumptions, coverage should be near the targets."""
    cov68, cov90 = [], []
    for seed in range(6):
        f = build_feature_frame(make_history(n=900, seed=100 + seed, drift=0.0003, vol=0.015))
        r = walk_forward(f, 'short', 21)
        cov68.append(r['range68_coverage'])
        cov90.append(r['range90_coverage'])
    assert 0.55 <= np.mean(cov68) <= 0.85
    assert 0.80 <= np.mean(cov90) <= 0.98


def test_walk_forward_report(provider):
    r = analyze('GOOD', provider=provider)
    t = r['track_record']
    assert t['horizon_days'] == 63
    assert t['reliability'] in ('high', 'medium', 'low')
    assert 0 <= t['range68_coverage'] <= 1 and 0 <= t['range90_coverage'] <= 1
    assert t['risk_ratio'] == pytest.approx(1, abs=0.5)
    assert len(t['plain']) >= 3


def test_quick_forecast_legacy_shape(provider):
    out = quick_forecast('GOOD', provider=provider)
    assert set(['predicted_price', 'confidence', 'decision', 'reasoning']) <= set(out)
    assert out['decision'] in ('accept', 'caution', 'reject')
    assert 0 < out['confidence'] <= 0.95
    lo, hi = out['prediction_interval']
    assert lo < out['predicted_price'] < hi
    assert abs(out['predicted_price'] / out['current_price'] - 1) < 0.01   # one day: stay near today


# ---------------------------------------------------------------- no AI in calculations

def test_analyze_never_calls_claude(provider):
    """The engine is calculation only: even with a working CLI it uses the deterministic explanation."""
    from app.ai import set_claude_cli
    runner = FakeRunner(structured={'headline': 'x'})
    set_claude_cli(fake_cli(runner))
    try:
        r = analyze('GOOD', provider=provider)
    finally:
        set_claude_cli(None)
    assert r['explanation']['source'] == 'template'
    assert not [c for c in runner.calls if '--version' not in c['cmd']]


def test_no_buy_sell_language_in_templates(provider):
    for sym in ('GOOD', 'PENNY'):
        text = str(analyze(sym, provider=provider)['explanation']).lower()
        for word in ('you should buy', 'you should sell', 'buy now', 'sell now', 'strong buy', 'target price', 'recommend buying'):
            assert word not in text


def test_pillar_scores_are_finite_on_flat_prices():
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=400)
    flat = pd.DataFrame({'Open': 100.0, 'High': 100.0, 'Low': 100.0, 'Close': 100.0, 'Volume': 1e6}, index=idx)
    f = build_feature_frame(flat)
    row = f.iloc[-1].to_dict()
    for fn in (scoring.score_trend, scoring.score_momentum, scoring.score_stability):
        s = fn(row).score
        assert s is None or math.isfinite(s)
