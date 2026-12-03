"""
Market data access for the analysis engine (Yahoo Finance via yfinance).

* Symbols default to NSE (``RELIANCE`` -> ``RELIANCE.NS``).
* The benchmark is the NIFTY 50 index (``^NSEI``).
* Results are cached in memory for a few minutes so a page refresh does not
  re-download three years of prices.

The ``MarketDataProvider`` interface lets tests inject synthetic data.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional

import pandas as pd

from app.utils.symbol_utils import normalize_symbol

logger = logging.getLogger(__name__)

BENCHMARK_SYMBOL = '^NSEI'
BENCHMARK_NAME = 'NIFTY 50'

# Only the fundamentals the engine uses; keeps the payload small and explicit.
FUNDAMENTAL_KEYS = (
    'longName', 'shortName', 'sector', 'industry', 'marketCap', 'trailingPE', 'forwardPE',
    'priceToBook', 'returnOnEquity', 'debtToEquity', 'profitMargins', 'earningsGrowth',
    'revenueGrowth', 'trailingEps', 'dividendYield', 'heldPercentInsiders', 'currency',
    'quoteType', 'exchange',
)


@dataclass
class StockData:
    symbol: str
    history: pd.DataFrame            # columns: Open, High, Low, Close, Volume (daily, tz-naive index)
    benchmark: Optional[pd.DataFrame]
    info: Dict[str, Any] = field(default_factory=dict)
    results_dates: List[date] = field(default_factory=list)   # past and announced quarterly results (IST dates)


class MarketDataError(RuntimeError):
    pass


def clean_history(df: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Flatten yfinance quirks: MultiIndex columns, tz-aware index, NaN rows."""
    if df is None or len(df) == 0:
        return pd.DataFrame(columns=['Open', 'High', 'Low', 'Close', 'Volume'])
    df = df.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    keep = [c for c in ('Open', 'High', 'Low', 'Close', 'Volume') if c in df.columns]
    df = df[keep]
    idx = pd.to_datetime(df.index)
    if getattr(idx, 'tz', None) is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep='last')].sort_index()
    df = df.dropna(subset=['Close'])
    df = df[df['Close'] > 0]
    if 'Volume' in df.columns:
        df['Volume'] = df['Volume'].fillna(0)
    return df


def parse_news_item(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Normalise one yfinance news entry (both the old flat and the newer ``content`` shape)."""
    c = raw.get('content') if isinstance(raw.get('content'), dict) else raw
    title = (c.get('title') or '').strip()
    if not title:
        return None
    url = (c.get('canonicalUrl') or {}).get('url') if isinstance(c.get('canonicalUrl'), dict) else c.get('link')
    published = c.get('pubDate') or c.get('providerPublishTime')
    if isinstance(published, (int, float)):
        published = pd.Timestamp(published, unit='s', tz='UTC').isoformat()
    publisher = (c.get('provider') or {}).get('displayName') if isinstance(c.get('provider'), dict) else c.get('publisher')
    return {
        'id': str(c.get('id') or raw.get('uuid') or raw.get('id') or title)[:80],
        'title': title[:300],
        'summary': (c.get('summary') or c.get('description') or '')[:600],
        'publisher': publisher or '',
        'published': str(published or '')[:25],
        'url': url if isinstance(url, str) and url.startswith(('https://', 'http://')) else None,
    }


class YFinanceProvider:
    """Default provider. Thread-safe, with a small TTL cache."""

    def __init__(self, ttl_seconds: int = 600, period: str = '5y'):
        self.ttl = ttl_seconds
        self.period = period
        self._cache: Dict[str, tuple] = {}
        self._lock = threading.Lock()

    def _cached(self, key: str, loader):
        now = time.time()
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:
                return hit[1]
        value = loader()
        with self._lock:
            self._cache[key] = (now + self.ttl, value)
        return value

    def history(self, symbol: str) -> pd.DataFrame:
        import yfinance as yf

        def load():
            raw = yf.Ticker(symbol).history(period=self.period, auto_adjust=True)
            return clean_history(raw)

        return self._cached(f'h:{symbol}', load)

    def info(self, symbol: str) -> Dict[str, Any]:
        import yfinance as yf

        def load():
            try:
                raw = yf.Ticker(symbol).info or {}
            except Exception as exc:  # yfinance raises many kinds of errors on bad symbols
                logger.warning('fundamentals unavailable for %s: %s', symbol, exc)
                raw = {}
            return {k: raw.get(k) for k in FUNDAMENTAL_KEYS if raw.get(k) is not None}

        return self._cached(f'i:{symbol}', load)

    def results_dates(self, symbol: str) -> List[date]:
        """Quarterly results announcement dates (past and upcoming) in Indian time. Empty if unavailable."""
        import yfinance as yf

        def load():
            try:
                raw = yf.Ticker(symbol).get_earnings_dates(limit=100)
            except Exception as exc:
                logger.info('results dates unavailable for %s: %s', symbol, exc)
                return []
            if raw is None or len(raw) == 0:
                return []
            idx = pd.DatetimeIndex(raw.index)
            idx = idx.tz_convert('Asia/Kolkata') if idx.tz is not None else idx
            return sorted({ts.date() for ts in idx})

        return self._cached(f'r:{symbol}', load)

    def news(self, symbol: str) -> List[Dict[str, Any]]:
        """Recent Yahoo Finance headlines as plain dicts. Often includes stories about other companies."""
        import yfinance as yf

        def load():
            try:
                raw = yf.Ticker(symbol).news or []
            except Exception as exc:
                logger.info('news unavailable for %s: %s', symbol, exc)
                return []
            return [item for item in (parse_news_item(r) for r in raw) if item]

        return self._cached(f'n:{symbol}', load)

    def financials(self, symbol: str) -> Dict[str, Any]:
        """Quarterly revenue and profit, yearly EBIT, interest and operating cash flow, analyst revisions.

        Plain JSON-friendly values, newest first. yfinance only has the latest filings, so this is not
        point-in-time data and must not be used to backtest.
        """
        import yfinance as yf

        def rows(frame, wanted):
            out = []
            if frame is None or len(frame) == 0:
                return out
            for col in frame.columns:
                rec = {'end': pd.Timestamp(col).strftime('%Y-%m-%d')}
                for key, label in wanted.items():
                    v = frame.at[label, col] if label in frame.index else None
                    rec[key] = None if v is None or pd.isna(v) else float(v)
                out.append(rec)
            return sorted(out, key=lambda r: r['end'], reverse=True)

        def load():
            t = yf.Ticker(symbol)
            out: Dict[str, Any] = {'quarters': [], 'years': [], 'revisions': None}
            try:
                out['quarters'] = rows(t.quarterly_income_stmt, {'revenue': 'Total Revenue', 'net_income': 'Net Income'})
                years = rows(t.income_stmt, {'ebit': 'EBIT', 'interest': 'Interest Expense'})
                cash = {r['end']: r['ocf'] for r in rows(t.cashflow, {'ocf': 'Operating Cash Flow'})}
                for y in years:
                    y['ocf'] = cash.get(y['end'])
                out['years'] = years
            except Exception as exc:
                logger.info('financial statements unavailable for %s: %s', symbol, exc)
            try:
                rev = t.eps_revisions
                if rev is not None and len(rev):
                    years = rev.reindex(['0y', '+1y'])
                    up = years.get('upLast30days', pd.Series(dtype=float)).fillna(0).sum()
                    down = years.get('downLast30days', pd.Series(dtype=float)).fillna(0).sum()
                    out['revisions'] = {'up30': float(up), 'down30': float(down)}
            except Exception as exc:
                logger.info('estimate revisions unavailable for %s: %s', symbol, exc)
            return out

        return self._cached(f'f:{symbol}', load)

    def load(self, symbol: str) -> StockData:
        history = self.history(symbol)
        if history.empty:
            raise MarketDataError(f'No price data found for {symbol}. Check the symbol (e.g. RELIANCE, TCS, INFY).')
        try:
            bench = self.history(BENCHMARK_SYMBOL)
        except Exception as exc:
            logger.warning('benchmark download failed: %s', exc)
            bench = None
        return StockData(symbol=symbol, history=history, benchmark=bench, info=self.info(symbol),
                         results_dates=self.results_dates(symbol))


_provider: Any = None


def get_provider():
    global _provider
    if _provider is None:
        _provider = YFinanceProvider()
    return _provider


def set_provider(provider) -> None:
    """Swap the data provider (used by tests)."""
    global _provider
    _provider = provider


def resolve_symbol(raw: str) -> str:
    """User input -> Yahoo symbol. Bare tickers are treated as NSE."""
    raw = (raw or '').strip().upper().replace(' ', '')
    if not raw:
        raise MarketDataError('Please enter a stock symbol, e.g. RELIANCE or TCS.')
    if raw.startswith('^'):
        return raw
    return normalize_symbol(raw, 'NSE')
