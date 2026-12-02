import pytest

from app.quant import market_data
from app.api import analysis_routes
from app.ai import set_claude_cli
from tests.helpers import FakeRunner, default_provider, fake_cli

pytestmark = pytest.mark.api


@pytest.fixture(autouse=True)
def fake_world():
    """Synthetic market data and a Claude CLI that is 'not installed' unless a test swaps it."""
    original = market_data._provider
    market_data.set_provider(default_provider())
    set_claude_cli(fake_cli(FakeRunner(), enabled=False))
    analysis_routes._reports.clear()
    yield
    market_data.set_provider(original)
    set_claude_cli(None)
    analysis_routes._reports.clear()


def test_requires_login(client):
    assert client.get('/api/analyze/GOOD').status_code in (302, 401)
    assert client.get('/learn').status_code in (302, 401)


def test_learn_page_renders(logged_in_client):
    res = logged_in_client.get('/learn')
    assert res.status_code == 200
    body = res.data.decode()
    assert 'Report card' in body and 'learn.js' in body


def test_analyze_returns_report(logged_in_client):
    res = logged_in_client.get('/api/analyze/good?horizon=long')
    assert res.status_code == 200
    data = res.get_json()
    assert data['success'] is True
    report = data['report']
    assert report['symbol'] == 'GOOD.NS'
    assert report['horizon']['key'] == 'long'
    assert report['explanation']['source'] == 'template'


def test_analyze_is_cached(logged_in_client):
    provider = market_data.get_provider()
    logged_in_client.get('/api/analyze/GOOD')
    logged_in_client.get('/api/analyze/GOOD')
    assert provider.loads == 1


def test_unknown_symbol_404_and_bad_horizon_400(logged_in_client):
    res = logged_in_client.get('/api/analyze/NOPE')
    assert res.status_code == 404 and res.get_json()['success'] is False
    assert logged_in_client.get('/api/analyze/GOOD?horizon=decade').status_code == 400


def test_errors_never_echo_exception_text(logged_in_client, monkeypatch):
    """Upstream error text (paths, URLs, internals) is logged, not sent to the browser."""
    secret = '/srv/private/path token=abc123'

    def boom(*_a, **_k):
        raise market_data.MarketDataError(secret)
    monkeypatch.setattr(analysis_routes, 'analyze', boom)
    res = logged_in_client.get('/api/analyze/TCS')
    assert res.status_code == 404 and secret not in res.get_data(as_text=True)
    assert 'TCS' in res.get_json()['error']

    def crash(*_a, **_k):
        raise ValueError(secret)
    monkeypatch.setattr(analysis_routes, 'analyze', crash)
    res = logged_in_client.get('/api/analyze/INFY')
    assert res.status_code == 500 and secret not in res.get_data(as_text=True)

    res = logged_in_client.get('/api/analyze/compare?symbols=TCS,INFY')
    assert secret not in res.get_data(as_text=True)


def test_explain_falls_back_without_cli(logged_in_client):
    data = logged_in_client.get('/api/analyze/GOOD/explain').get_json()
    assert data['ai_used'] is False
    assert data['explanation']['source'] == 'template'


def test_explain_uses_claude_when_available(logged_in_client):
    ok = {'headline': 'Plain headline', 'simple_summary': 'Plain words.', 'good_points': ['Good'],
          'watch_outs': [], 'learning_tip': 'Look at peers.'}
    set_claude_cli(fake_cli(FakeRunner(structured=ok)))
    data = logged_in_client.get('/api/analyze/GOOD/explain').get_json()
    assert data['ai_used'] is True
    assert data['explanation']['headline'] == 'Plain headline'


def test_compare(logged_in_client):
    data = logged_in_client.get('/api/analyze/compare?symbols=GOOD,PENNY,NOPE').get_json()
    assert data['success'] is True
    assert [s['ticker'] for s in data['stocks']] == ['GOOD', 'PENNY']
    assert data['errors'][0]['symbol'] == 'NOPE'
    assert set(data['stocks'][0]['pillars']) == {'trend', 'momentum', 'stability', 'quality', 'valuation', 'liquidity'}
    assert logged_in_client.get('/api/analyze/compare?symbols=GOOD').status_code == 400


def test_glossary_method_and_llm_status(logged_in_client):
    terms = logged_in_client.get('/api/analyze/glossary').get_json()['terms']
    assert any(t['key'] == 'pe' for t in terms)
    method = logged_in_client.get('/api/analyze/method').get_json()
    assert method['study']['stocks'] == 50 and method['plain']
    status = logged_in_client.get('/api/analyze/llm-status').get_json()
    assert status['provider'] == 'claude_cli' and status['available'] is False


def test_model_status_reports_claude_cli(logged_in_client):
    set_claude_cli(fake_cli(FakeRunner()))
    data = logged_in_client.get('/api/settings/model-status').get_json()
    assert data['success'] is True
    assert data['active_model'] == 'claude_cli'
    assert data['claude_cli']['available'] is True
