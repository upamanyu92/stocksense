"""
Whole-market board from NSE's latest full bhavcopy (one row per listed stock for one trading day).

Everything here is arithmetic on the published file: close, change from the previous close, traded value,
delivery %. Names come from NSE's list of equities. No model, no AI.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import date, timedelta
from typing import Any, Dict, Optional

import pandas as pd

from app.quant.screen.nse import NSEArchiveError, NSEArchives

logger = logging.getLogger(__name__)

SERIES = ('EQ', 'BE')          # normal and trade-for-trade equity
LOOKBACK_DAYS = 10             # calendar days to search back for the latest published file
LIQUID_VALUE = 1e7             # ₹1 crore traded: movers below this are mostly thin trades
MOVERS = 6
CACHE_SECONDS = 600
SORTS = {
    'traded_value': ('traded_value', False), 'change_pct': ('change_pct', False),
    'losers': ('change_pct', True), 'close': ('close', False),
    'delivery_pct': ('delivery_pct', False), 'symbol': ('symbol', True),
}

_cache: Dict[str, Any] = {}
_lock = threading.Lock()


def _names(archives: NSEArchives) -> Dict[str, str]:
    try:
        return archives.equity_names()
    except NSEArchiveError as exc:
        logger.warning('equity list unavailable: %s', exc)
        return {}


def build(archives: NSEArchives) -> Optional[Dict[str, Any]]:
    """The latest trading day's board, or None when no file from the last ``LOOKBACK_DAYS`` days is available."""
    day, frame = archives.today, None
    for _ in range(LOOKBACK_DAYS):
        if day.weekday() < 5:
            try:
                frame = archives.bhavcopy(day)
            except NSEArchiveError as exc:
                logger.warning('bhavcopy %s unavailable: %s', day, exc)
                frame = None
            if frame is not None and len(frame):
                break
        day -= timedelta(days=1)
    if frame is None or not len(frame):
        return None

    df = frame[frame['series'].isin(SERIES)].dropna(subset=['close', 'prev_close']).copy()
    df = df[df['prev_close'] > 0]
    df['change'] = df['close'] - df['prev_close']
    df['change_pct'] = df['change'] / df['prev_close'] * 100
    names = _names(archives)
    df['name'] = df['symbol'].map(names).fillna(df['symbol'])
    df = df.drop_duplicates('symbol', keep='first')

    rows = [{
        'symbol': r.symbol, 'name': r.name, 'series': r.series,
        'close': round(float(r.close), 2), 'change': round(float(r.change), 2),
        'change_pct': round(float(r.change_pct), 2),
        'high': None if pd.isna(r.high) else round(float(r.high), 2),
        'low': None if pd.isna(r.low) else round(float(r.low), 2),
        'traded_value': None if pd.isna(r.traded_value) else float(r.traded_value),
        'delivery_pct': None if pd.isna(r.delivery_pct) else round(float(r.delivery_pct), 2),
    } for r in df.itertuples(index=False)]

    liquid = [r for r in rows if (r['traded_value'] or 0) >= LIQUID_VALUE]
    by = lambda key, rev: sorted(liquid, key=lambda r: r[key] if r[key] is not None else 0, reverse=rev)[:MOVERS]  # noqa: E731
    up = sum(1 for r in rows if r['change'] > 0)
    down = sum(1 for r in rows if r['change'] < 0)
    return {
        'as_of': day.isoformat(),
        'rows': rows,
        'breadth': {'advances': up, 'declines': down, 'unchanged': len(rows) - up - down, 'total': len(rows)},
        'movers': {
            'gainers': by('change_pct', True),
            'losers': by('change_pct', False),
            'most_traded': by('traded_value', True),
        },
        'liquid_floor': LIQUID_VALUE,
    }


def latest(archives: Optional[NSEArchives] = None) -> Optional[Dict[str, Any]]:
    """``build`` cached in memory for ``CACHE_SECONDS``."""
    with _lock:
        hit = _cache.get('board')
        if hit and time.time() - hit[0] < CACHE_SECONDS and (archives is None):
            return hit[1]
    board = build(archives or NSEArchives(today=date.today()))
    if archives is None:
        with _lock:
            _cache['board'] = (time.time(), board)
    return board


def page(board: Dict[str, Any], q: str = '', sort: str = 'traded_value', page_no: int = 1,
         per_page: int = 25) -> Dict[str, Any]:
    """Filter by symbol or name, sort and slice the board's rows."""
    rows = board['rows']
    q = (q or '').strip().upper()
    if q:
        rows = [r for r in rows if q in r['symbol'] or q in r['name'].upper()]
    key, ascending = SORTS.get(sort, SORTS['traded_value'])
    missing = float('inf') if ascending else float('-inf')
    if key == 'symbol':
        rows = sorted(rows, key=lambda r: r['symbol'])
    else:
        rows = sorted(rows, key=lambda r: missing if r[key] is None else r[key], reverse=not ascending)
    total = len(rows)
    pages = max(1, -(-total // per_page))
    page_no = min(max(1, page_no), pages)
    start = (page_no - 1) * per_page
    return {'rows': rows[start:start + per_page], 'total': total, 'page': page_no, 'pages': pages,
            'per_page': per_page, 'sort': sort if sort in SORTS else 'traded_value'}
