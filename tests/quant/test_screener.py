"""Small-cap screener (app/quant/screen): filters, families, ranking, the random-basket check and the report."""
import json

import numpy as np
import pandas as pd
import pytest

from app.quant.screen import backtest, families, filters, rank, report
from app.quant.screen.run import load_governance, run_screen
from tests.helpers import FakeProvider, make_history

pytestmark = pytest.mark.quant
TH = filters.Thresholds()

STRONG_FIN = {
    'quarters': [{'end': f'Q{i}', 'revenue': r, 'net_income': r * 0.12} for i, r in enumerate([130, 120, 110, 100, 100, 95])],
    'years': [{'end': '2026', 'ebit': 50, 'interest': 5, 'ocf': 30}, {'end': '2025', 'ebit': 40, 'interest': 5, 'ocf': 25},
              {'end': '2024', 'ebit': 30, 'interest': 5, 'ocf': 20}],
    'revisions': {'up30': 5, 'down30': 0},
}
FLAT_FIN = {
    'quarters': [{'end': f'Q{i}', 'revenue': 100, 'net_income': 10} for i in range(6)],
    'years': [{'end': '2026', 'ebit': 20, 'interest': 2, 'ocf': 15}, {'end': '2025', 'ebit': 20, 'interest': 2, 'ocf': 16},
              {'end': '2024', 'ebit': 20, 'interest': 2, 'ocf': 14}],
    'revisions': {'up30': 1, 'down30': 2},
}
UP = [f'UP{i:02d}' for i in range(8)]
FLAT = [f'FLAT{i:02d}' for i in range(28)]


def _pump_history():
    h = make_history(seed=50, drift=0.0, vol=0.01, volume=3_000_000)
    h = h.copy()
    lift = np.linspace(1.0, 1.7, 20)
    for col in ('Open', 'High', 'Low', 'Close'):
        h.iloc[-20:, h.columns.get_loc(col)] *= lift
    h.iloc[-20:, h.columns.get_loc('Volume')] = 1_000_000
    return h


def _universe():
    stocks, fin, industries = {}, {}, {}
    for i, s in enumerate(UP):
        stocks[f'{s}.NS'] = (make_history(seed=10 + i, drift=0.003, vol=0.01, volume=3_000_000),
                             {'sector': 'Industrials', 'debtToEquity': 30.0, 'trailingPE': 30.0, 'marketCap': 8e10})
        fin[f'{s}.NS'] = STRONG_FIN
        industries[s] = 'Capital Goods' if i % 2 else 'Chemicals'
    for i, s in enumerate(FLAT):
        stocks[f'{s}.NS'] = (make_history(seed=100 + i, drift=0.0, vol=0.015, volume=3_000_000),
                             {'sector': 'Industrials', 'debtToEquity': 40.0, 'trailingPE': 20.0 + i, 'marketCap': 5e10})
        fin[f'{s}.NS'] = FLAT_FIN
        industries[s] = ['Capital Goods', 'Chemicals', 'Textiles'][i % 3]
    extra = {
        'THIN': (make_history(seed=200, volume=1_000), {'sector': 'Industrials'}),
        'TFT': (make_history(seed=201, volume=3_000_000), {'sector': 'Industrials'}),
        'PUMP': (_pump_history(), {'sector': 'Industrials'}),
        'DEBT': (make_history(seed=202, volume=3_000_000), {'sector': 'Industrials', 'debtToEquity': 250.0}),
        'BANK': (make_history(seed=203, volume=3_000_000), {'sector': 'Financial Services', 'debtToEquity': 900.0}),
    }
    for s, v in extra.items():
        stocks[f'{s}.NS'] = v
        fin[f'{s}.NS'] = FLAT_FIN
        industries[s] = 'Financial Services' if s == 'BANK' else 'Textiles'
    return FakeProvider(stocks, financials=fin), industries


class FakeNSE:
    def __init__(self, provider, industries):
        self.provider, self.industries = provider, industries

    def constituents(self, index='smallcap250'):
        return pd.DataFrame({'symbol': list(self.industries), 'name': [f'{s} Ltd' for s in self.industries],
                             'industry': list(self.industries.values())})

    def price_bands(self):
        return {s: {'series': 'BE' if s == 'TFT' else 'EQ', 'band': 20.0} for s in self.industries}

    def delivery_history(self, sessions=65, symbols=None):
        frames = []
        for s in symbols:
            h = self.provider.history(f'{s}.NS').tail(sessions)
            rising = s in UP
            frames.append(pd.DataFrame({
                'date': h.index, 'symbol': s, 'series': 'BE' if s == 'TFT' else 'EQ',
                'prev_close': h['Close'].shift(1).bfill().to_numpy(), 'high': h['High'].to_numpy(),
                'low': h['Low'].to_numpy(), 'close': h['Close'].to_numpy(),
                'traded_value': (h['Close'] * h['Volume']).to_numpy(),
                'delivery_pct': np.linspace(40, 55, len(h)) if rising else np.full(len(h), 40.0),
            }))
        return pd.concat(frames, ignore_index=True)


@pytest.fixture(scope='module')
def screen():
    provider, industries = _universe()
    return run_screen(provider=provider, nse=FakeNSE(provider, industries), governance={}, with_engine=False, workers=2)


# ---------------------------------------------------------------- end to end

def test_traps_are_removed_with_the_right_rule(screen):
    rules = {r['symbol']: r['rule'] for r in screen['removed']}
    assert rules['THIN'] == 'Liquidity'
    assert rules['TFT'] == 'Surveillance'
    assert rules['PUMP'] == 'Pump pattern'
    assert rules['DEBT'] == 'Balance sheet'
    assert 'BANK' not in rules   # banks skip the debt tests instead of failing them


def test_strong_stocks_rank_on_top_and_families_agree(screen):
    top = [r['symbol'] for r in screen['top']]
    assert set(UP) <= set(top)
    for r in screen['top']:
        assert len(r['judgement']['agree']) >= 3
        assert r['risk']['stop'] < r['risk']['price']
        assert r['signals'] and r['chart']['close']


def test_funnel_and_coverage_are_honest(screen):
    remaining = [f['remaining'] for f in screen['funnel']]
    assert remaining == sorted(remaining, reverse=True)
    coverage = {c['rule']: c for c in screen['coverage']}
    assert [c['rule'] for c in screen['coverage']] == [f['stage'] for f in screen['funnel'][2:]]
    assert coverage['Governance'].get('unknown') == screen['funnel'][4]['remaining']  # no governance file
    unavailable = {f['key'] for f in screen['families'] if not f['available']}
    assert unavailable == {'flows', 'catalysts'}
    json.dumps(screen)   # the API serves it as JSON


def test_report_writes_markdown_json_and_charts(screen, tmp_path):
    folder = report.write(screen, runs_dir=str(tmp_path))
    md = (tmp_path / folder.split('/')[-1] / 'report.md').read_text()
    assert '## Filter funnel' in md and '## Not checked' in md and 'UP0' in md
    saved = report.latest(str(tmp_path))
    assert saved['run_id'] and {'family_scores.png', 'prices.png', 'delivery.png'} <= set(saved['charts'])
    from app.api.screener_routes import CHART_FILES
    assert set(saved['charts']) <= set(CHART_FILES), 'the page can only serve charts listed in CHART_FILES'


# ---------------------------------------------------------------- filters

def test_liquidity_floor_follows_position_size():
    stock = {'history': make_history(volume=10_000, start_price=100)}   # about ₹10 lakh a day
    assert filters.liquidity(stock, TH).status == filters.FAIL
    assert filters.liquidity(stock, filters.Thresholds(position_inr=10_000)).status == filters.PASS


def test_surveillance_band_cut_and_circuit_days():
    assert filters.surveillance({'series': 'EQ', 'band': 5.0}, TH).status == filters.FAIL
    days = pd.DataFrame({'prev_close': [100.0] * 6, 'close': [110.0] * 6, 'high': [110.0] * 6, 'low': [100.0] * 6})
    assert filters.circuit_days(days, 10.0) == 6
    assert filters.surveillance({'series': 'EQ', 'band': 10.0, 'bhav': days}, TH).status == filters.FAIL
    assert filters.surveillance({}, TH).status == filters.UNKNOWN


def test_governance_uses_only_what_is_known():
    assert filters.governance({}, TH).status == filters.UNKNOWN
    assert filters.governance({'governance': {'pledge_percent': '35'}}, TH).status == filters.FAIL
    assert filters.governance({'governance': {'promoter_change_pp': '-3'}}, TH).status == filters.FAIL
    ok = filters.governance({'governance': {'pledge_percent': '0', 'promoter_change_pp': '1', 'audit_issue': ''}}, TH)
    assert ok.status == filters.PASS


def test_balance_sheet_cash_flow_and_interest_cover():
    burn = {'info': {'sector': 'Industrials'}, 'financials': {'years': [{'ocf': -1}, {'ocf': -2}, {'ocf': 5}]}}
    assert filters.balance_sheet(burn, TH).status == filters.FAIL
    thin_cover = {'info': {'sector': 'Industrials'}, 'financials': {'years': [{'ebit': 10, 'interest': 5, 'ocf': 1}]}}
    assert 'interest cover' in filters.balance_sheet(thin_cover, TH).detail
    assert filters.balance_sheet({'info': {}}, TH).status == filters.UNKNOWN


def test_value_trap_needs_cheap_price_and_falling_cash():
    s = {'info': {'trailingPE': 6.0}, 'financials': {'years': [{'ocf': 5}, {'ocf': 8}, {'ocf': 12}]}}
    assert filters.value_trap(s, cheap_pe=8.0).status == filters.FAIL
    s['financials']['years'][0]['ocf'] = 20
    assert filters.value_trap(s, cheap_pe=8.0).status == filters.PASS


def test_governance_file_parsing(tmp_path):
    path = tmp_path / 'governance.csv'
    path.write_text('symbol,on_asm_gsm,pledge_percent,promoter_change_pp,audit_issue\nabc,yes,,-1,\nXYZ,,40,,Late results\n')
    gov = load_governance(str(path))
    assert gov['ABC'] == {'on_asm_gsm': True, 'promoter_change_pp': '-1', 'audit_issue': ''}
    assert gov['XYZ'] == {'pledge_percent': '40', 'audit_issue': 'Late results'}


# ---------------------------------------------------------------- families and ranking

def test_growth_handles_losses():
    assert families.growth(120, 100) == pytest.approx(0.2)
    assert families.growth(5, -10) == families.GROWTH_CLIP[1]
    assert families.growth(-5, -10) is None


def test_percentile_spans_0_to_100():
    p = families.percentile(pd.Series([3.0, 1.0, None, 2.0]))
    assert (p.iloc[0], p.iloc[1], p.iloc[3]) == (100.0, 0.0, 50.0) and pd.isna(p.iloc[2])


def test_family_needs_enough_components():
    rows = [{'industry': 'X', 'components': {'return_3m': v, 'return_6m': None}} for v in (0.1, 0.2, 0.3)]
    families.score_families(rows)
    assert all(r['families']['momentum'] is None for r in rows)


def test_agreement_rules():
    assert rank.judge({'earnings': 80, 'momentum': 70, 'accumulation': 65})['kept']
    assert not rank.judge({'earnings': 80, 'momentum': 70, 'accumulation': 50})['kept']
    assert not rank.judge({'earnings': 90, 'momentum': 90, 'accumulation': 15})['kept']        # veto
    assert not rank.judge({'earnings': None, 'momentum': 90, 'accumulation': 90})['kept']      # too few families
    assert rank.composite({'earnings': 100, 'momentum': 0, 'accumulation': None}) == pytest.approx(100 * 0.30 / 0.55, abs=0.1)


# ---------------------------------------------------------------- random-basket check

def test_backtest_finds_no_edge_on_pure_noise():
    hist = {f'S{i}': make_history(n=900, seed=300 + i, drift=0.0, vol=0.02, volume=3_000_000) for i in range(60)}
    out = backtest.run(hist, {s: 'X' for s in hist}, top_n=10, n_random=500)
    assert out and out['period_count'] >= 5
    lo, hi = out['excess_95ci']
    assert lo <= 0 <= hi
    assert out['limits']
