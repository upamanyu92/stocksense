"""Endpoints removed as unused stay gone. /api/alerts/ in particular had no login check."""
import pytest

pytestmark = pytest.mark.api

REMOVED = [
    ('get', '/api/alerts/'), ('post', '/api/alerts/'), ('post', '/api/alerts/evaluate'),
    ('post', '/api/llm/ask'), ('post', '/api/backtest/run'), ('get', '/api/agentic/performance'),
    ('get', '/api/nse/count'), ('get', '/api/av/status'), ('get', '/api/predictions/status'),
    ('get', '/api/price_stream/status'), ('get', '/api/stocks/quote-by-name'),
    ('post', '/api/watchlist/reorder'), ('delete', '/api/chat/clear-history'),
    # one-theme redesign: gamification, data hub, paper trading and old dashboard widgets
    ('get', '/api/dashboard/overview'), ('get', '/api/dashboard/predictions-summary'),
    ('get', '/api/dashboard/recent-activity'), ('get', '/api/dashboard/user-level'),
    ('get', '/api/dashboard/sentiment'), ('get', '/api/dashboard/sector-heatmap'),
    ('get', '/api/dashboard/alerts-feed'), ('post', '/api/dashboard/paper-trade'),
    ('post', '/api/dashboard/record-trade'), ('get', '/api/dashboard/risk-meter'),
    ('get', '/api/av/quote/TCS'), ('get', '/api/stocks/list'),
    ('post', '/api/notifications/1/mark_sent'),
]


@pytest.mark.parametrize('method,path', REMOVED)
def test_removed_endpoint_is_gone(client, method, path):
    assert getattr(client, method)(path).status_code in (404, 405)
