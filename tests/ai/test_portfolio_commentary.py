"""Portfolio facts are calculated (app/quant/portfolio.py); Claude only explains them (app/ai/portfolio_commentary.py)."""
from app.ai import portfolio_commentary
from app.quant import portfolio
from tests.helpers import FakeRunner, fake_cli

HOLDINGS = [
    {'stock_symbol': 'TCS', 'pnl_percent': 12.0},
    {'stock_symbol': 'YESBANK', 'pnl_percent': -42.5},
    {'stock_symbol': 'ITC', 'pnl_percent': 3.1},
]
SUMMARY = {'holdings_count': 3, 'total_invested': 100000, 'total_current_value': 96000,
           'total_pnl': -4000, 'pnl_percent': -4.0}
ALLOCATION = [
    {'stock_symbol': 'TCS', 'allocation_percent': 70.0, 'invested_value': 70000},
    {'stock_symbol': 'YESBANK', 'allocation_percent': 20.0, 'invested_value': 20000},
    {'stock_symbol': 'ITC', 'allocation_percent': 10.0, 'invested_value': 10000},
]


def test_facts_are_calculated():
    f = portfolio.facts(HOLDINGS, SUMMARY, ALLOCATION)
    assert f['concentration'] == 'High'
    assert f['effective_holdings'] == round(1 / (0.7 ** 2 + 0.2 ** 2 + 0.1 ** 2), 1)
    assert f['over_weighted'] == [{'symbol': 'TCS', 'weight_percent': 70.0}]
    assert f['deep_losses'] == [{'symbol': 'YESBANK', 'pnl_percent': -42.5}]
    assert f['losing_holdings'] == 1 and f['risk_flags']


def test_template_text_for_every_kind():
    f = portfolio.facts(HOLDINGS, SUMMARY, ALLOCATION)
    for kind in portfolio.KINDS:
        assert portfolio.template_text(f, kind)
    assert 'High' in portfolio.template_text(f, 'risk')


def test_commentary_used_when_grounded():
    f = portfolio.facts(HOLDINGS, SUMMARY, ALLOCATION)
    runner = FakeRunner(text='TCS is 70.0% of the portfolio, so concentration is High.')
    assert portfolio_commentary.write(f, 'risk', llm=fake_cli(runner)).startswith('TCS is 70.0%')
    prompt = next(c for c in runner.calls if '--version' not in c['cmd'])['input']
    assert 'FACTS' in prompt and '"concentration": "High"' in prompt


def test_commentary_rejected_when_it_invents_numbers():
    f = portfolio.facts(HOLDINGS, SUMMARY, ALLOCATION)
    llm = fake_cli(FakeRunner(text='Your risk score is 87 and TCS could reach ₹5,400.'))
    assert portfolio_commentary.write(f, 'risk', llm=llm) is None


def test_commentary_none_without_cli():
    f = portfolio.facts(HOLDINGS, SUMMARY, ALLOCATION)
    assert portfolio_commentary.write(f, 'summary', llm=fake_cli(FakeRunner(), enabled=False)) is None
