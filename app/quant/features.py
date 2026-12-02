"""Build the per-day feature frame used by scoring, outlook and backtest."""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from app.quant import indicators as ind


def build_feature_frame(history: pd.DataFrame, benchmark: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    close = history['Close'].astype(float)
    volume = history['Volume'].astype(float) if 'Volume' in history.columns else pd.Series(0.0, index=close.index)

    f = pd.DataFrame(index=close.index)
    f['close'] = close
    f['ret1d'] = close.pct_change()
    f['sma20'] = ind.sma(close, 20)
    f['sma50'] = ind.sma(close, 50)
    f['sma200'] = ind.sma(close, 200)
    f['sma200_slope20'] = f['sma200'] / f['sma200'].shift(20) - 1
    f['r21'] = ind.pct_change_over(close, 21)
    f['r126'] = ind.pct_change_over(close, 126)
    f['r252'] = ind.pct_change_over(close, 252)
    f['vol252'] = ind.rolling_vol(close, 252)
    f['vol63'] = ind.rolling_vol(close, 63)
    f['ewma_vol'] = ind.ewma_vol(close)
    # Daily risk estimate used for ranges: half fast (EWMA), half slow (1-year).
    slow_daily = f['vol252'] / np.sqrt(252)
    f['sigma_d'] = (0.5 * f['ewma_vol'] + 0.5 * slow_daily).fillna(f['ewma_vol']).fillna(slow_daily)
    vol = f['vol252'].replace(0, np.nan)
    f['m6'] = f['r126'] / vol            # NSE-style volatility-adjusted momentum
    f['m12'] = f['r252'] / vol
    f['mdd252'] = ind.rolling_max_drawdown(close, 252)
    f['rsi14'] = ind.rsi(close, 14)
    f['macd_hist'] = ind.macd(close)['hist']
    f['traded_value60'] = (close * volume).rolling(60, min_periods=20).mean()
    f['high252'] = close.rolling(252, min_periods=60).max()
    f['low252'] = close.rolling(252, min_periods=60).min()

    if benchmark is not None and len(benchmark) > 0:
        bclose = benchmark['Close'].astype(float).reindex(close.index).ffill()
        f['bench_close'] = bclose
        f['bench_r126'] = ind.pct_change_over(bclose, 126)
        f['bench_r252'] = ind.pct_change_over(bclose, 252)
        f['rs126'] = f['r126'] - f['bench_r126']
        f['beta252'] = ind.rolling_beta(close, bclose, 252)
    else:
        for col in ('bench_close', 'bench_r126', 'bench_r252', 'rs126', 'beta252'):
            f[col] = np.nan
    return f
