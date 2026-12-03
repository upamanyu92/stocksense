"""
Latest price, change and a short price line for indices, stocks and holdings.

Prices are daily closes from the shared market-data provider (cached), so the "latest" price is today's close
so far during market hours and the last close otherwise; ``as_of`` says which day it is. A symbol with no data
comes back with ``available: False`` and no numbers, never a made-up value.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Iterable, Optional

from app.quant.market_data import MarketDataError, resolve_symbol

logger = logging.getLogger(__name__)

SPARK_DAYS = 30
MAX_SYMBOLS = 60


def snapshot(provider, symbol: str, spark_days: int = SPARK_DAYS, name: Optional[str] = None) -> dict:
    """One symbol: latest close, change vs the previous close, and the last ``spark_days`` closes."""
    item = {'symbol': symbol, 'name': name or symbol, 'available': False, 'price': None, 'change': None,
            'change_pct': None, 'as_of': None, 'spark': []}
    try:
        ticker = symbol if symbol.startswith('^') else resolve_symbol(symbol)
        closes = provider.history(ticker)['Close'].dropna()
    except (MarketDataError, Exception) as exc:
        logger.info('no price data for %s: %s', symbol, exc)
        return item
    if len(closes) < 2:
        return item
    last, prev = float(closes.iloc[-1]), float(closes.iloc[-2])
    item.update({
        'available': True,
        'price': round(last, 2),
        'change': round(last - prev, 2),
        'change_pct': round((last / prev - 1) * 100, 2) if prev else None,
        'as_of': closes.index[-1].strftime('%Y-%m-%d'),
        'spark': [round(float(v), 2) for v in closes.iloc[-spark_days:]],
    })
    return item


def snapshots(provider, symbols: Iterable[str], spark_days: int = SPARK_DAYS, workers: int = 8) -> Dict[str, dict]:
    """``snapshot`` for many symbols at once, keyed by the symbol as given (duplicates and blanks dropped)."""
    unique = list(dict.fromkeys(s.strip().upper() for s in symbols if s and s.strip()))[:MAX_SYMBOLS]
    if not unique:
        return {}
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(unique)))) as pool:
        results = list(pool.map(lambda s: snapshot(provider, s, spark_days), unique))
    return dict(zip(unique, results))
