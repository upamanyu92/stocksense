"""
Causal technical indicators.

Every function only looks backwards in time (rolling windows, EWMs), so the
value on day *t* uses data up to and including day *t*. That lets the same
feature frame drive both today's report and the walk-forward accuracy check
without look-ahead leakage.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window, min_periods=window).mean()


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False, min_periods=span).mean()


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI (0-100)."""
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(loss != 0, 100.0)


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({'macd': line, 'signal': sig, 'hist': line - sig})


def log_returns(close: pd.Series) -> pd.Series:
    return np.log(close).diff()


def rolling_vol(close: pd.Series, window: int = TRADING_DAYS) -> pd.Series:
    """Annualised volatility of daily log returns over ``window`` days."""
    return log_returns(close).rolling(window, min_periods=max(20, window // 2)).std() * math.sqrt(TRADING_DAYS)


def ewma_vol(close: pd.Series, lam: float = 0.94) -> pd.Series:
    """RiskMetrics EWMA daily volatility (not annualised)."""
    r2 = log_returns(close).pow(2)
    return np.sqrt(r2.ewm(alpha=1 - lam, adjust=False, min_periods=20).mean())


def pct_change_over(close: pd.Series, days: int) -> pd.Series:
    return close / close.shift(days) - 1


def rolling_max_drawdown(close: pd.Series, window: int = TRADING_DAYS) -> pd.Series:
    """Worst peak-to-trough fall inside each trailing window (a negative number)."""
    def _mdd(values: np.ndarray) -> float:
        peaks = np.maximum.accumulate(values)
        return float(np.min(values / peaks - 1))

    return close.rolling(window, min_periods=max(20, window // 2)).apply(_mdd, raw=True)


def rolling_beta(stock_close: pd.Series, bench_close: pd.Series, window: int = TRADING_DAYS) -> pd.Series:
    s = log_returns(stock_close)
    b = log_returns(bench_close.reindex(stock_close.index).ffill())
    cov = s.rolling(window, min_periods=window // 2).cov(b)
    var = b.rolling(window, min_periods=window // 2).var()
    return cov / var.replace(0, np.nan)


def scale(value: Optional[float], lo: float, hi: float) -> Optional[float]:
    """Map ``value`` linearly so ``lo`` -> 0 and ``hi`` -> 100, clamped.

    ``lo`` may be greater than ``hi`` for "lower is better" metrics.
    """
    if value is None or isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if hi == lo:
        return 50.0
    pos = (float(value) - lo) / (hi - lo)
    return float(max(0.0, min(1.0, pos)) * 100)
