"""The dashboard's market card must show real index data, or say it is unavailable."""
import pandas as pd
import pytest

from app.quant import market_data
from tests.helpers import FakeProvider, make_history

pytestmark = pytest.mark.api


class BrokenProvider:
    def history(self, symbol):
        raise RuntimeError('network down')


@pytest.fixture
def use_provider():
    original = market_data._provider
    yield market_data.set_provider
    market_data.set_provider(original)


def _indices(resp):
    assert resp.status_code == 200
    body = resp.get_json()
    assert body['success'] is True
    return {i['symbol']: i for i in body['indices'] if i['type'] == 'index'}


def test_requires_login(client):
    assert client.get('/api/dashboard/market-indices').status_code in (302, 401)


def test_values_come_from_the_provider(logged_in_client, use_provider):
    nifty = make_history(n=60, seed=7, start_price=26000)
    sensex = make_history(n=60, seed=8, start_price=85000)
    bank = make_history(n=60, seed=9, start_price=59000)
    use_provider(FakeProvider({'^NSEI': (nifty, {}), '^BSESN': (sensex, {}), '^NSEBANK': (bank, {})}))

    idx = _indices(logged_in_client.get('/api/dashboard/market-indices'))

    assert list(idx) == ['^NSEI', '^BSESN', '^NSEBANK']
    n = idx['^NSEI']
    last, prev = float(nifty['Close'].iloc[-1]), float(nifty['Close'].iloc[-2])
    assert n['available'] is True
    assert n['name'] == 'NIFTY 50'
    assert n['value'] == pytest.approx(last, abs=0.01)
    assert n['change'] == pytest.approx(last - prev, abs=0.01)
    assert n['p_change'] == pytest.approx((last / prev - 1) * 100, abs=0.01)
    assert n['as_of'] == nifty.index[-1].strftime('%Y-%m-%d')
    assert len(n['spark']) == 20
    assert n['spark'][-1] == pytest.approx(last, abs=0.01)
    # The old hardcoded numbers must be gone.
    assert n['value'] != 22456.80
    assert idx['^BSESN']['value'] == pytest.approx(float(sensex['Close'].iloc[-1]), abs=0.01)


def test_unavailable_when_provider_fails(logged_in_client, use_provider):
    use_provider(BrokenProvider())

    idx = _indices(logged_in_client.get('/api/dashboard/market-indices'))

    assert len(idx) == 3
    for item in idx.values():
        assert item['available'] is False
        assert item['value'] is None and item['p_change'] is None and item['spark'] == []


def test_partial_data_marks_only_missing_index(logged_in_client, use_provider):
    use_provider(FakeProvider({'^NSEI': (make_history(n=30, seed=1, start_price=26000), {}),
                               '^BSESN': (pd.DataFrame(columns=['Close']), {})}))

    idx = _indices(logged_in_client.get('/api/dashboard/market-indices'))

    assert idx['^NSEI']['available'] is True
    assert idx['^BSESN']['available'] is False   # empty history
    assert idx['^NSEBANK']['available'] is False  # unknown symbol
