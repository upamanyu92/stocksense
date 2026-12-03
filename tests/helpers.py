"""Synthetic market data and fakes shared by the engine, API and LLM tests."""
import json
import subprocess
from datetime import datetime

import numpy as np
import pandas as pd

from app.quant.market_data import StockData, clean_history


def make_history(n=800, drift=0.0004, vol=0.015, start_price=500.0, seed=1, volume=2_000_000, end=None):
    """Geometric random walk ending today (so the 'stale price' flag does not fire)."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=end or datetime.now().date(), periods=n)
    rets = rng.normal(drift, vol, n)
    close = start_price * np.exp(np.cumsum(rets))
    df = pd.DataFrame({
        'Open': close * (1 - 0.002), 'High': close * 1.01, 'Low': close * 0.99,
        'Close': close, 'Volume': np.full(n, float(volume)),
    }, index=idx)
    return clean_history(df)


GOOD_INFO = {
    'longName': 'Steady Growth Ltd', 'sector': 'Technology', 'marketCap': 5e12,
    'trailingPE': 18.0, 'priceToBook': 3.0, 'returnOnEquity': 0.24, 'debtToEquity': 15.0,
    'profitMargins': 0.18, 'earningsGrowth': 0.18, 'trailingEps': 40.0,
}
BAD_INFO = {
    'longName': 'Shaky Penny Ltd', 'sector': 'Industrials', 'marketCap': 2e9,
    'trailingPE': None, 'priceToBook': 0.8, 'returnOnEquity': -0.10, 'debtToEquity': 320.0,
    'profitMargins': -0.05, 'earningsGrowth': -0.40, 'trailingEps': -2.0,
}


class FakeProvider:
    """Stands in for YFinanceProvider: maps Yahoo symbols to synthetic data."""

    def __init__(self, stocks, benchmark=None, results=None, headlines=None, financials=None):
        self.stocks = stocks  # {yahoo_symbol: (history, info)}
        self.fin = financials or {}         # {yahoo_symbol: financials dict}
        self.results = results or {}        # {yahoo_symbol: [date, ...]}
        self.headlines = headlines or {}    # {yahoo_symbol: [news dict, ...]}
        self.benchmark = benchmark if benchmark is not None else make_history(seed=99, drift=0.0003, vol=0.01, start_price=18000)
        self.loads = 0

    def history(self, symbol):
        if symbol in self.stocks:
            return self.stocks[symbol][0]
        return pd.DataFrame(columns=['Open', 'High', 'Low', 'Close', 'Volume'])

    def load(self, symbol):
        from app.quant.market_data import MarketDataError
        self.loads += 1
        if symbol not in self.stocks:
            raise MarketDataError(f'No price data found for {symbol}.')
        hist, info = self.stocks[symbol]
        return StockData(symbol=symbol, history=hist, benchmark=self.benchmark, info=dict(info),
                         results_dates=list(self.results.get(symbol, [])))

    def news(self, symbol):
        return list(self.headlines.get(symbol, []))

    def info(self, symbol):
        return dict(self.stocks[symbol][1]) if symbol in self.stocks else {}

    def financials(self, symbol):
        return self.fin.get(symbol, {})


def with_results_jumps(hist, every=63, jump_sd=6.0, seed=7, first=40):
    """Add a big move on synthetic 'results days' every ``every`` rows. Returns (history, results dates)."""
    rng = np.random.default_rng(seed)
    close = hist['Close'].to_numpy().copy()
    dates = []
    for i in range(first, len(close), every):
        close[i:] *= float(np.exp(rng.normal(0, jump_sd * 0.015)))
        dates.append(hist.index[i].date())
    out = hist.copy()
    for col in ('Open', 'High', 'Low', 'Close'):
        out[col] = out[col] / hist['Close'] * close
    return out, dates


def default_provider():
    return FakeProvider({
        'GOOD.NS': (make_history(seed=3, drift=0.0012, vol=0.012, start_price=800, volume=3_000_000), GOOD_INFO),
        'PENNY.NS': (make_history(seed=4, drift=-0.0015, vol=0.045, start_price=30, volume=50_000), BAD_INFO),
        'NEWCO.NS': (make_history(n=120, seed=5, start_price=200), {'longName': 'New Listing Ltd'}),
    })


class FakeRunner:
    """Records CLI invocations and returns canned ``claude -p --output-format json`` payloads."""

    def __init__(self, structured=None, text='ok', is_error=False, version_rc=0, raise_exc=None):
        self.calls = []
        self.structured = structured
        self.text = text
        self.is_error = is_error
        self.version_rc = version_rc
        self.raise_exc = raise_exc

    def __call__(self, cmd, **kwargs):
        self.calls.append({'cmd': cmd, **kwargs})
        if '--version' in cmd:
            return subprocess.CompletedProcess(cmd, self.version_rc, stdout='9.9.9 (Claude Code)\n', stderr='')
        if self.raise_exc:
            raise self.raise_exc
        payload = {
            'type': 'result', 'subtype': 'error_during_execution' if self.is_error else 'success',
            'is_error': self.is_error, 'result': self.text if self.structured is None else json.dumps(self.structured),
            'total_cost_usd': 0.001, 'duration_ms': 42, 'modelUsage': {'claude-sonnet-test': {}},
        }
        if self.structured is not None:
            payload['structured_output'] = self.structured
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr='')


def fake_cli(runner, **settings):
    from app.ai import ClaudeCLI, ClaudeCLISettings
    base = {'binary': '/bin/sh', 'model': 'sonnet', 'cache_ttl': 0}  # /bin/sh exists, so binary_path() resolves
    base.update(settings)
    return ClaudeCLI(ClaudeCLISettings(**base), runner=runner)
