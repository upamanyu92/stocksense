"""Endpoints removed as unused stay gone. /api/alerts/ in particular had no login check."""
import pytest

pytestmark = pytest.mark.api

REMOVED = [
    ('get', '/api/alerts/'), ('post', '/api/alerts/'), ('post', '/api/alerts/evaluate'),
    ('post', '/api/llm/ask'), ('post', '/api/backtest/run'), ('get', '/api/agentic/performance'),
    ('get', '/api/nse/count'), ('get', '/api/av/status'), ('get', '/api/predictions/status'),
    ('get', '/api/price_stream/status'), ('get', '/api/stocks/quote-by-name'),
    ('post', '/api/watchlist/reorder'), ('delete', '/api/chat/clear-history'),
]


@pytest.mark.parametrize('method,path', REMOVED)
def test_removed_endpoint_is_gone(client, method, path):
    assert getattr(client, method)(path).status_code in (404, 405)
