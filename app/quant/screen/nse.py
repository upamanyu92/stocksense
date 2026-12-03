"""
NSE's public archive files, downloaded politely and cached on disk.

* Index constituents (``ind_niftysmallcap250list.csv``): symbol, company, industry.
* Price bands (``sec_list.csv``): each symbol's series and daily price band. A band cut to 5% or 2%, or a
  trade-for-trade series (BE, BZ), is a surveillance signal.
* Full bhavcopy with delivery (``sec_bhavdata_full_DDMMYYYY.csv``): one file per trading day with prices,
  traded value and delivery %.
* Listed equities and ETFs (``EQUITY_L.csv``, ``eq_etfseclist.csv``): ISIN to NSE symbol, used to read broker
  holdings statements that list ISINs instead of symbols.

These are static files NSE publishes for download, fetched one at a time with a pause between them. Daily
files never change once published, so they are cached forever; the lists are refreshed once a day.
"""
from __future__ import annotations

import io
import logging
import os
import time
from datetime import date, timedelta
from typing import Dict, List, Optional

import pandas as pd

logger = logging.getLogger(__name__)

ARCHIVE = 'https://nsearchives.nseindia.com'
INDEX_FILES = {'smallcap250': 'ind_niftysmallcap250list.csv', 'midcap150': 'ind_niftymidcap150list.csv',
               'nifty500': 'ind_nifty500list.csv'}
HEADERS = {'User-Agent': 'Mozilla/5.0 (StockSense research)', 'Accept': 'text/csv,*/*'}
PAUSE_SECONDS = 0.4
DEFAULT_CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
                             'data', 'cache', 'nse')


class NSEArchiveError(RuntimeError):
    pass


class NSEArchives:
    def __init__(self, cache_dir: str = DEFAULT_CACHE, session=None, today: Optional[date] = None):
        self.cache_dir = cache_dir
        self.session = session
        self.today = today or date.today()
        os.makedirs(cache_dir, exist_ok=True)

    # ------------------------------------------------------------------ fetching
    def _get(self, url: str) -> Optional[bytes]:
        """Body of ``url``, or None for a 404 (holidays have no daily file)."""
        import requests
        sess = self.session or requests.Session()
        self.session = sess
        time.sleep(PAUSE_SECONDS)
        resp = sess.get(url, headers=HEADERS, timeout=30)
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise NSEArchiveError(f'{url} returned HTTP {resp.status_code}')
        return resp.content

    def _cached_file(self, name: str, url: str, max_age_days: Optional[int]) -> Optional[bytes]:
        path = os.path.join(self.cache_dir, name)
        missing = path + '.missing'
        if os.path.exists(path):
            age = (time.time() - os.path.getmtime(path)) / 86400
            if max_age_days is None or age < max_age_days:
                with open(path, 'rb') as fh:
                    return fh.read()
        if max_age_days is None and os.path.exists(missing):
            return None
        try:
            body = self._get(url)
        except Exception as exc:
            if os.path.exists(path):      # stale copy beats nothing
                logger.warning('NSE download failed (%s); using cached %s', exc, name)
                with open(path, 'rb') as fh:
                    return fh.read()
            raise NSEArchiveError(f'Could not download {name}: {exc}') from exc
        if body is None:
            if max_age_days is None:
                open(missing, 'w').close()
            return None
        with open(path, 'wb') as fh:
            fh.write(body)
        return body

    # ------------------------------------------------------------------ files
    def constituents(self, index: str = 'smallcap250') -> pd.DataFrame:
        """Columns: symbol, name, industry."""
        name = INDEX_FILES[index]
        body = self._cached_file(name, f'{ARCHIVE}/content/indices/{name}', max_age_days=1)
        if body is None:
            raise NSEArchiveError(f'{name} not found')
        df = pd.read_csv(io.BytesIO(body))
        df.columns = [c.strip() for c in df.columns]
        out = pd.DataFrame({'symbol': df['Symbol'].str.strip(), 'name': df['Company Name'].str.strip(),
                            'industry': df['Industry'].str.strip()})
        return out.drop_duplicates('symbol').reset_index(drop=True)

    def price_bands(self) -> Dict[str, Dict[str, object]]:
        """{symbol: {'series': 'EQ', 'band': 20.0 or None for no band}}."""
        body = self._cached_file('sec_list.csv', f'{ARCHIVE}/content/equities/sec_list.csv', max_age_days=1)
        if body is None:
            return {}
        df = pd.read_csv(io.BytesIO(body), dtype=str)
        df.columns = [c.strip() for c in df.columns]
        out: Dict[str, Dict[str, object]] = {}
        for _, r in df.iterrows():
            band = str(r.get('Band') or '').strip()
            out[str(r['Symbol']).strip()] = {
                'series': str(r.get('Series') or '').strip(),
                'band': float(band) if band.replace('.', '', 1).isdigit() else None,
            }
        return out

    def isin_symbols(self) -> Dict[str, str]:
        """ISIN -> NSE symbol for every listed equity and ETF."""
        out: Dict[str, str] = {}
        for name, isin_col, sym_col in (('EQUITY_L.csv', 'ISIN NUMBER', 'SYMBOL'),
                                        ('eq_etfseclist.csv', 'ISINNumber', 'Symbol')):
            body = self._cached_file(name, f'{ARCHIVE}/content/equities/{name}', max_age_days=1)
            if not body:
                continue
            df = pd.read_csv(io.BytesIO(body), dtype=str, encoding_errors='replace')
            df.columns = [c.strip() for c in df.columns]
            if isin_col not in df or sym_col not in df:
                logger.warning('%s has no %s/%s columns', name, isin_col, sym_col)
                continue
            for isin, sym in zip(df[isin_col], df[sym_col]):
                if isinstance(isin, str) and isinstance(sym, str) and isin.strip() and sym.strip():
                    out[isin.strip().upper()] = sym.strip().upper()
        return out

    def equity_names(self) -> Dict[str, str]:
        """NSE symbol -> company name for every listed equity."""
        body = self._cached_file('EQUITY_L.csv', f'{ARCHIVE}/content/equities/EQUITY_L.csv', max_age_days=1)
        if not body:
            return {}
        df = pd.read_csv(io.BytesIO(body), dtype=str, encoding_errors='replace')
        df.columns = [c.strip() for c in df.columns]
        if 'SYMBOL' not in df or 'NAME OF COMPANY' not in df:
            return {}
        return {str(s).strip().upper(): str(n).strip() for s, n in zip(df['SYMBOL'], df['NAME OF COMPANY'])
                if isinstance(s, str) and isinstance(n, str)}

    def bhavcopy(self, day: date) -> Optional[pd.DataFrame]:
        stamp = day.strftime('%d%m%Y')
        name = f'sec_bhavdata_full_{stamp}.csv'
        body = self._cached_file(name, f'{ARCHIVE}/products/content/{name}',
                                 max_age_days=None if day < self.today else 0.2)
        if body is None:
            return None
        df = pd.read_csv(io.BytesIO(body), dtype=str, skipinitialspace=True)
        df.columns = [c.strip() for c in df.columns]
        num = lambda c: pd.to_numeric(df[c].str.strip().replace('-', None), errors='coerce')  # noqa: E731
        return pd.DataFrame({
            'date': pd.Timestamp(day), 'symbol': df['SYMBOL'].str.strip(), 'series': df['SERIES'].str.strip(),
            'prev_close': num('PREV_CLOSE'), 'high': num('HIGH_PRICE'), 'low': num('LOW_PRICE'),
            'close': num('CLOSE_PRICE'), 'traded_value': num('TURNOVER_LACS') * 1e5, 'delivery_pct': num('DELIV_PER'),
        })

    def delivery_history(self, sessions: int = 65, symbols: Optional[List[str]] = None,
                         max_calendar_days: int = 120) -> pd.DataFrame:
        """The last ``sessions`` trading days of bhavcopy rows (series EQ/BE/BZ), oldest first."""
        frames: List[pd.DataFrame] = []
        wanted = set(symbols) if symbols else None
        day = self.today
        for _ in range(max_calendar_days):
            if len(frames) >= sessions:
                break
            if day.weekday() < 5:
                try:
                    df = self.bhavcopy(day)
                except NSEArchiveError as exc:
                    logger.warning('skipping bhavcopy %s: %s', day, exc)
                    df = None
                if df is not None and len(df):
                    df = df[df['series'].isin(['EQ', 'BE', 'BZ'])]
                    if wanted is not None:
                        df = df[df['symbol'].isin(wanted)]
                    frames.append(df)
            day -= timedelta(days=1)
        if not frames:
            return pd.DataFrame(columns=['date', 'symbol', 'series', 'prev_close', 'high', 'low', 'close',
                                         'traded_value', 'delivery_pct'])
        return pd.concat(frames[::-1], ignore_index=True)
