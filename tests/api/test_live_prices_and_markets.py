"""Prices on Home, Portfolio and Markets come from real closes; notifications are scoped to the signed-in user."""
from datetime import date

import pandas as pd
import pytest

from app.quant import market_board, market_data, quotes
from tests.helpers import FakeProvider, make_history

pytestmark = pytest.mark.api


@pytest.fixture
def use_provider():
    original = market_data._provider
    yield market_data.set_provider
    market_data.set_provider(original)


# ---------------------------------------------------------------- quotes
def test_snapshot_uses_last_two_closes():
    hist = make_history(n=60, seed=3, start_price=3500)
    snap = quotes.snapshot(FakeProvider({'TCS.NS': (hist, {})}), 'TCS')
    last, prev = float(hist['Close'].iloc[-1]), float(hist['Close'].iloc[-2])
    assert snap['available'] is True and snap['symbol'] == 'TCS'
    assert snap['price'] == pytest.approx(last, abs=0.01)
    assert snap['change_pct'] == pytest.approx((last / prev - 1) * 100, abs=0.01)
    assert len(snap['spark']) == quotes.SPARK_DAYS
    assert snap['as_of'] == hist.index[-1].strftime('%Y-%m-%d')


def test_snapshot_without_data_has_no_numbers():
    snap = quotes.snapshot(FakeProvider({}), 'NOSUCH')
    assert snap['available'] is False
    assert snap.get('price') is None and snap.get('change_pct') is None


def test_quotes_endpoint(logged_in_client, app, use_provider):
    use_provider(FakeProvider({'TCS.NS': (make_history(n=40, seed=4), {})}))
    assert app.test_client().get('/api/stocks/quotes?symbols=TCS').status_code in (302, 401)
    assert logged_in_client.get('/api/stocks/quotes?symbols=').status_code == 400
    too_many = ','.join(f'S{i}' for i in range(quotes.MAX_SYMBOLS + 1))
    assert logged_in_client.get(f'/api/stocks/quotes?symbols={too_many}').status_code == 400
    body = logged_in_client.get('/api/stocks/quotes?symbols=tcs,NOSUCH').get_json()
    assert body['quotes']['TCS']['available'] is True
    assert body['quotes']['NOSUCH']['available'] is False


# ---------------------------------------------------------------- portfolio
def test_refresh_prices_stores_value_at_latest_close(logged_in_client, use_provider):
    hist = make_history(n=40, seed=5, start_price=4000)
    use_provider(FakeProvider({'TCS.NS': (hist, {})}))
    body = logged_in_client.post('/api/portfolio/refresh-prices').get_json()
    assert body['success'] is True
    tcs = next(h for h in body['holdings'] if h['stock_symbol'] == 'TCS')
    last = float(hist['Close'].iloc[-1])
    assert tcs['price_available'] is True
    assert tcs['current_value'] == pytest.approx(10 * last, abs=0.05)          # seeded: 10 shares, ₹35,000 invested
    assert tcs['pnl'] == pytest.approx(10 * last - 35000, abs=0.05)
    assert body['summary']['total_current_value'] == pytest.approx(10 * last, abs=0.05)


def test_refresh_prices_keeps_stored_value_without_data(logged_in_client, use_provider):
    use_provider(FakeProvider({}))
    tcs = next(h for h in logged_in_client.post('/api/portfolio/refresh-prices').get_json()['holdings']
               if h['stock_symbol'] == 'TCS')
    assert tcs['price_available'] is False
    assert tcs['current_value'] == 3600                                         # seeded value untouched


def test_portfolio_facts(logged_in_client, app):
    assert app.test_client().get('/api/portfolio/facts').status_code in (302, 401)
    body = logged_in_client.get('/api/portfolio/facts').get_json()
    assert body['success'] is True and isinstance(body['facts'], dict)


# ---------------------------------------------------------------- market board
class FakeArchives:
    def __init__(self, frames, names=None, today=date(2026, 12, 3)):
        self.frames, self.names, self.today = frames, names or {}, today

    def bhavcopy(self, day):
        return self.frames.get(day)

    def equity_names(self):
        return dict(self.names)


def _bhav(day, rows):
    return pd.DataFrame([{'date': pd.Timestamp(day), 'symbol': s, 'series': series, 'prev_close': pc, 'high': c * 1.01,
                          'low': c * 0.99, 'close': c, 'traded_value': tv, 'delivery_pct': 50.0}
                         for s, series, pc, c, tv in rows])


BOARD_ROWS = [
    ('BIGUP', 'EQ', 100.0, 110.0, 5e8),      # +10%, liquid
    ('THINUP', 'EQ', 10.0, 15.0, 1e5),       # +50% but only ₹1 lakh traded: not a "mover"
    ('BIGDOWN', 'EQ', 200.0, 180.0, 2e9),    # −10%, most traded
    ('FLAT', 'BE', 50.0, 50.0, 3e7),
    ('BOND1', 'N1', 100.0, 101.0, 9e9),      # not an equity series
]


def test_board_uses_latest_published_day_and_filters_movers():
    wed = date(2026, 12, 2)                  # Thursday's file not published yet
    board = market_board.build(FakeArchives({wed: _bhav(wed, BOARD_ROWS)}, {'BIGUP': 'Big Up Ltd'}))
    assert board['as_of'] == '2026-12-02'
    assert board['breadth'] == {'advances': 2, 'declines': 1, 'unchanged': 1, 'total': 4}
    assert [r['symbol'] for r in board['movers']['gainers']][:1] == ['BIGUP']
    assert 'THINUP' not in [r['symbol'] for r in board['movers']['gainers']]
    assert board['movers']['most_traded'][0]['symbol'] == 'BIGDOWN'
    assert board['movers']['losers'][0]['change_pct'] == pytest.approx(-10.0)
    names = {r['symbol']: r['name'] for r in board['rows']}
    assert names['BIGUP'] == 'Big Up Ltd' and names['FLAT'] == 'FLAT'


def test_board_page_filters_sorts_and_clamps():
    day = date(2026, 12, 3)
    board = market_board.build(FakeArchives({day: _bhav(day, BOARD_ROWS)}, {'BIGUP': 'Big Up Ltd'}))
    assert [r['symbol'] for r in market_board.page(board, sort='change_pct')['rows']][0] == 'THINUP'
    assert [r['symbol'] for r in market_board.page(board, sort='losers')['rows']][0] == 'BIGDOWN'
    assert [r['symbol'] for r in market_board.page(board, q='big up')['rows']] == ['BIGUP']
    p = market_board.page(board, sort='nonsense', page_no=99, per_page=10)
    assert p['sort'] == 'traded_value' and p['page'] == 1 and p['pages'] == 1


def test_board_is_none_without_files():
    assert market_board.build(FakeArchives({})) is None


def test_market_endpoint(logged_in_client, app, monkeypatch):
    day = date(2026, 12, 3)
    board = market_board.build(FakeArchives({day: _bhav(day, BOARD_ROWS)}))
    monkeypatch.setattr(market_board, 'latest', lambda: board)
    assert app.test_client().get('/api/stocks/market').status_code in (302, 401)
    body = logged_in_client.get('/api/stocks/market?sort=losers&per_page=10').get_json()
    assert body['success'] is True and body['as_of'] == '2026-12-03'
    assert body['rows'][0]['symbol'] == 'BIGDOWN' and body['total'] == 4
    monkeypatch.setattr(market_board, 'latest', lambda: None)
    assert logged_in_client.get('/api/stocks/market').status_code == 503


# ---------------------------------------------------------------- notifications
def test_notifications_are_scoped_to_the_user(logged_in_client, app):
    from app.db.services.alert_service import insert_notification
    insert_notification(None, 1, 'TCS', 'mine')
    insert_notification(None, 2, 'INFY', 'someone else')
    insert_notification(None, None, 'DAILY_BRIEF', 'for everyone')
    assert app.test_client().get('/api/notifications/').status_code in (302, 401)
    got = {n['message'] for n in logged_in_client.get('/api/notifications/').get_json()['notifications']}
    assert got == {'mine', 'for everyone'}
