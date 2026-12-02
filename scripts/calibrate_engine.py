"""
Re-run the calibration study behind ``app/quant/calibration.py``.

    python -m scripts.calibrate_engine                # 50 default NSE stocks, 10 years
    python -m scripts.calibrate_engine --out calib.json

Downloads daily prices from Yahoo Finance (a few minutes), then prints:
  * quantiles of standardized h-day moves (-> Z_QUANTILES), with out-of-sample
    coverage when fitted on half the stocks and tested on the other half
  * base rates of "higher after h days" (-> P_UP, before the survivorship haircut)
  * decile breakpoints of raw pillar scores (-> PILLAR_DECILES)
  * rank IC of the price-only score vs forward returns (direction edge)
  * stability score vs next-63-day realised volatility (risk edge)
  * the results-day study behind ``events.py``: the market-wide results-day variance (-> MARKET_K) and
    1-week / 1-month coverage in results vs quiet windows, plain vs adjusted, scored on 2022 onwards

Paste the printed tables into calibration.py if you decide to update them.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import warnings

import numpy as np
import pandas as pd

from app.quant import calibration, events, outlook, scoring
from app.quant.features import build_feature_frame
from app.quant.market_data import BENCHMARK_SYMBOL, clean_history

DEFAULT_STOCKS = (
    "RELIANCE TCS HDFCBANK INFY ICICIBANK HINDUNILVR ITC SBIN BHARTIARTL KOTAKBANK LT AXISBANK ASIANPAINT "
    "MARUTI SUNPHARMA TITAN ULTRACEMCO BAJFINANCE NESTLEIND WIPRO HCLTECH POWERGRID NTPC ONGC TATASTEEL "
    "JSWSTEEL M&M TECHM ADANIPORTS COALINDIA DRREDDY CIPLA BRITANNIA EICHERMOT HEROMOTOCO GRASIM BAJAJFINSV "
    "INDUSINDBK DIVISLAB TATACONSUM TRENT PERSISTENT DIXON POLYCAB IRCTC IDEA YESBANK SUZLON PNB BEL"
).split()
HORIZONS = [1, 5, 21, 63, 126, 252]
RESULT_HORIZONS = [5, 21]
QS = [0.05, 0.16, 0.5, 0.84, 0.95]
SPLIT = pd.Timestamp('2022-01-01')


def results_dates(ticker):
    try:
        raw = ticker.get_earnings_dates(limit=100)
    except Exception:
        return []
    if raw is None or len(raw) == 0:
        return []
    idx = pd.DatetimeIndex(raw.index)
    return sorted({ts.date() for ts in (idx.tz_convert('Asia/Kolkata') if idx.tz is not None else idx)})


def collect(stocks, period: str, step: int) -> pd.DataFrame:
    import yfinance as yf

    bench = clean_history(yf.Ticker(BENCHMARK_SYMBOL).history(period=period, auto_adjust=True))
    rows, event_rows = [], []
    for i, name in enumerate(stocks):
        ticker = yf.Ticker(name + '.NS')
        hist = clean_history(ticker.history(period=period, auto_adjust=True))
        if len(hist) < 600:
            print(f'skip {name}: only {len(hist)} days', file=sys.stderr)
            continue
        f = build_feature_frame(hist, bench)
        prof = events.build_profile(f, results_dates(ticker))
        if prof is not None:
            for pos, k in zip(prof.done_pos, prof.k_each):
                event_rows.append({'stock': name, 'date': f.index[pos], 'k': k})
        logc = np.log(f['close'].to_numpy())
        sig = f['sigma_d'].to_numpy()
        logr = np.log(f['close']).diff()
        fvol = logr[::-1].rolling(63).std()[::-1].shift(-1) * math.sqrt(252)
        for t in range(260, len(f) - 1, step):
            if not np.isfinite(sig[t]):
                continue
            row = f.iloc[t]
            mu_d = outlook.daily_drift(f, t)
            rec = {
                'stock': name, 'grp': i % 2, 'date': f.index[t],
                'trend_raw': scoring.score_trend(row, calibrated=False).score,
                'momentum_raw': scoring.score_momentum(row, calibrated=False).score,
                'stability_raw': scoring.score_stability(row, calibrated=False).score,
                'score_short': scoring.technical_score(row, 'short'),
                'score_medium': scoring.technical_score(row, 'medium'),
                'score_long': scoring.technical_score(row, 'long'),
                'fvol63': fvol.iloc[t],
            }
            for h in RESULT_HORIZONS:
                scale, when = events.window_scale(f, prof, h, t)
                rec[f's{h}'], rec[f'ev{h}'] = scale, when is not None
            for h in HORIZONS:
                if t + h < len(f):
                    fwd = logc[t + h] - logc[t]
                    rec[f'r{h}'] = fwd
                    rec[f'e{h}'] = (fwd - mu_d * h) / (sig[t] * math.sqrt(h))
            rows.append(rec)
        print(f'{name}: {len(hist)} days', file=sys.stderr)
    return pd.DataFrame(rows), pd.DataFrame(event_rows)


def results_study(df: pd.DataFrame, ev: pd.DataFrame) -> dict:
    """Coverage of the 68% / 90% bands from 2022 on, split by whether the window holds a results day."""
    out = {'events': int(len(ev)),
           'market_k_before_2022': round(float(ev[ev['date'] < SPLIT]['k'].mean()), 2) if len(ev) else None}
    test = df[df['date'] >= SPLIT]
    for h in RESULT_HORIZONS:
        q = np.array(calibration.z_quantiles(h))
        for group, sel in (('results', test[f'ev{h}']), ('quiet', ~test[f'ev{h}'])):
            g = test[sel & test[f'e{h}'].notna()]
            for name, scale in (('plain', 1.0), ('adjusted', g[f's{h}'])):
                z = g[f'e{h}']
                out[f'h{h}_{group}_{name}'] = {
                    'n': int(len(g)),
                    '68': round(float(((z >= q[1] * scale) & (z <= q[3] * scale)).mean()), 3),
                    '90': round(float(((z >= q[0] * scale) & (z <= q[4] * scale)).mean()), 3),
                }
    return out


def summarize(df: pd.DataFrame) -> dict:
    out = {'observations': int(len(df)), 'stocks': int(df['stock'].nunique()),
           'period': [str(df['date'].min().date()), str(df['date'].max().date())],
           'z_quantiles': {}, 'out_of_sample_coverage': {}, 'p_up': {}, 'pillar_deciles': {}, 'direction_ic': {}}
    for h in HORIZONS:
        e = df[[f'e{h}', 'grp']].dropna()
        out['z_quantiles'][h] = [round(float(v), 3) for v in np.quantile(e[f'e{h}'], QS)]
        q = np.quantile(e[e.grp == 0][f'e{h}'], QS)
        test = e[e.grp == 1][f'e{h}']
        out['out_of_sample_coverage'][h] = {
            '68': round(float(((test >= q[1]) & (test <= q[3])).mean()), 3),
            '90': round(float(((test >= q[0]) & (test <= q[4])).mean()), 3),
        }
        out['p_up'][h] = round(float((df[f'r{h}'].dropna() > 0).mean()), 3)
    for p in ('trend', 'momentum', 'stability'):
        out['pillar_deciles'][p] = [round(float(v), 1) for v in np.nanquantile(df[f'{p}_raw'], np.linspace(0, 1, 11))]
    for hz, h in (('short', 21), ('medium', 63), ('long', 126)):
        d = df[[f'score_{hz}', f'r{h}']].dropna()
        out['direction_ic'][hz] = round(float(d[f'score_{hz}'].corr(d[f'r{h}'], method='spearman')), 3)
    x = df[['stability_raw', 'fvol63']].dropna()
    out['stability_vs_future_vol_spearman'] = round(float(x['stability_raw'].corr(x['fvol63'], method='spearman')), 3)
    return out


def main(argv=None):
    warnings.filterwarnings('ignore')
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--stocks', nargs='*', default=DEFAULT_STOCKS)
    ap.add_argument('--period', default='10y')
    ap.add_argument('--step', type=int, default=5)
    ap.add_argument('--out', help='write the summary JSON here')
    args = ap.parse_args(argv)
    df, ev = collect(args.stocks, args.period, args.step)
    summary = summarize(df)
    summary['results_study'] = results_study(df, ev)
    text = json.dumps(summary, indent=2)
    print(text)
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as fh:
            fh.write(text)


if __name__ == '__main__':
    main()
