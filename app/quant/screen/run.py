"""
Runs the small-cap screen end to end and returns a JSON-friendly result.

    universe (NSE index list)
      -> price filters on everyone: liquidity, surveillance, pump pattern
      -> fundamentals for the survivors only: governance, balance sheet, value trap
      -> signal families -> agreement and ranking -> stop level, gap risk and engine view for the top N
      -> optional price-only check against random baskets

No AI is involved. ``report.write`` turns the result into Markdown and charts.
"""
from __future__ import annotations

import csv
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import pandas as pd

from app.quant import plain_language
from app.quant.market_data import get_provider
from app.quant.screen import backtest as screen_backtest
from app.quant.screen import families as fam
from app.quant.screen import filters as flt
from app.quant.screen import rank as rnk
from app.quant.screen.nse import NSEArchives

logger = logging.getLogger(__name__)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SCREEN_DIR = os.path.join(ROOT, 'data', 'screener')
GOVERNANCE_FILE = os.path.join(SCREEN_DIR, 'governance.csv')
TRUE = {'1', 'true', 'yes', 'y'}


def load_governance(path: str = GOVERNANCE_FILE) -> Dict[str, Dict[str, Any]]:
    """Optional hand-collected data: symbol, on_asm_gsm, pledge_percent, promoter_change_pp, audit_issue.

    A blank cell means "not known"; a column that is missing means "not checked" for everyone.
    """
    if not os.path.exists(path):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    with open(path, newline='', encoding='utf-8') as fh:
        for row in csv.DictReader(fh):
            sym = (row.get('symbol') or '').strip().upper()
            if not sym:
                continue
            rec: Dict[str, Any] = {}
            if (row.get('on_asm_gsm') or '').strip():
                rec['on_asm_gsm'] = row['on_asm_gsm'].strip().lower() in TRUE
            for key in ('pledge_percent', 'promoter_change_pp'):
                if (row.get(key) or '').strip():
                    rec[key] = row[key].strip()
            if 'audit_issue' in row:
                rec['audit_issue'] = (row.get('audit_issue') or '').strip()
            out[sym] = rec
    return out


def _parallel(fn, items, workers):
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, items))


def _signals(r: Dict[str, Any]) -> List[str]:
    c = r['components']
    out = []
    if c.get('revenue_yoy') is not None:
        out.append(f"Revenue {c['revenue_yoy']:+.0%} year on year")
    if c.get('profit_yoy') is not None:
        out.append(f"Profit {c['profit_yoy']:+.0%} year on year" + (' (accelerating)' if (c.get('profit_accel') or 0) > 0 else ''))
    if c.get('revisions') is not None:
        out.append(f"Analyst revisions {'mostly up' if c['revisions'] > 0.2 else 'mostly down' if c['revisions'] < -0.2 else 'mixed'}")
    if c.get('return_6m') is not None:
        out.append(f"6-month return {c['return_6m']:+.0%}" +
                   (f" ({c['return_6m_vs_industry']:+.0%} vs its industry)" if c.get('return_6m_vs_industry') is not None else ''))
    if c.get('above_sma200') is not None:
        out.append(f"{abs(c['above_sma200']):.0%} {'above' if c['above_sma200'] >= 0 else 'below'} its 200-day average")
    if c.get('delivery_change') is not None:
        out.append(f"Delivery % {c['delivery_change']:+.1f} points vs the previous 40 sessions")
    return out


def _chart_series(s: Dict[str, Any], days: int = 250) -> Dict[str, Any]:
    close = s['history']['Close'].astype(float)
    frame = pd.DataFrame({'close': close, 'sma50': close.rolling(50).mean(), 'sma200': close.rolling(200).mean()}).tail(days)
    out: Dict[str, Any] = {'dates': [d.strftime('%Y-%m-%d') for d in frame.index]}
    for col in frame.columns:
        out[col] = [None if pd.isna(v) else round(float(v), 2) for v in frame[col]]
    b = s.get('bhav')
    if b is not None and len(b):
        out['delivery_dates'] = [d.strftime('%Y-%m-%d') for d in b['date']]
        out['delivery_pct'] = [None if pd.isna(v) else round(float(v), 1) for v in b['delivery_pct']]
    return out


def _engine_view(symbol: str, provider) -> Optional[Dict[str, Any]]:
    from app.quant.engine import analyze
    try:
        rep = analyze(symbol, horizon='medium', explain=False, provider=provider)
    except Exception as exc:
        logger.info('engine view unavailable for %s: %s', symbol, exc)
        return None
    q = next((o for o in rep['outlook'] if o['days'] == 63), None)
    track = rep.get('track_record') or {}
    return {
        'health_score': rep['score']['value'], 'health_label': rep['score']['label'],
        'risk_level': (rep.get('risk') or {}).get('level'),
        'prob_up_3m': q and q['prob_up'], 'range68_3m': q and q['range_68'],
        'range_reliability': track.get('reliability'),
        'red_flags': [f['title'] for f in rep['red_flags']],
    }


def run_screen(index: str = 'smallcap250', thresholds: flt.Thresholds = flt.Thresholds(), top_n: int = 20,
               provider=None, nse: Optional[NSEArchives] = None, governance: Optional[Dict[str, Dict]] = None,
               with_backtest: bool = True, with_engine: bool = True, workers: int = 8,
               progress: Callable[[str], None] = lambda msg: None) -> Dict[str, Any]:
    provider = provider or get_provider()
    nse = nse or NSEArchives()
    governance = load_governance() if governance is None else governance

    progress('Loading the index list and price bands')
    universe = nse.constituents(index)
    bands = nse.price_bands()
    progress('Loading delivery data (NSE bhavcopy)')
    bhav_all = nse.delivery_history(sessions=65, symbols=list(universe['symbol']))
    bhav_by = {s: g.sort_values('date').reset_index(drop=True) for s, g in bhav_all.groupby('symbol')} if len(bhav_all) else {}

    progress(f'Loading prices for {len(universe)} stocks')
    def load_history(sym):
        try:
            return provider.history(f'{sym}.NS')
        except Exception as exc:
            logger.info('no prices for %s: %s', sym, exc)
            return pd.DataFrame()
    histories = dict(zip(universe['symbol'], _parallel(load_history, list(universe['symbol']), workers)))

    stocks: List[Dict[str, Any]] = []
    removed: List[Dict[str, str]] = []
    funnel = [{'stage': f'NSE {index} list', 'remaining': len(universe)}]
    no_prices = 0
    for _, u in universe.iterrows():
        hist = histories.get(u['symbol'])
        if hist is None or len(hist) < 130:
            no_prices += 1
            removed.append({'symbol': u['symbol'], 'rule': 'Price history', 'detail': 'under 6 months of prices'})
            continue
        b = bhav_by.get(u['symbol'])
        band = bands.get(u['symbol'], {})
        stocks.append({'symbol': u['symbol'], 'name': u['name'], 'industry': u['industry'], 'history': hist, 'bhav': b,
                       'series': band.get('series') or (None if b is None else b['series'].iloc[-1]),
                       'band': band.get('band'), 'governance': governance.get(u['symbol'], {}), 'checks': []})
    funnel.append({'stage': 'At least 6 months of prices', 'remaining': len(stocks), 'removed': no_prices})

    coverage: Dict[str, Dict[str, int]] = {}

    def apply(rule_fns, label_fn=None):
        nonlocal stocks
        for fn in rule_fns:
            kept = []
            for s in stocks:
                chk = fn(s, thresholds) if label_fn is None else label_fn(fn, s)
                s['checks'].append(chk)
                coverage.setdefault(chk.rule, {}).setdefault(chk.status, 0)
                coverage[chk.rule][chk.status] += 1
                if chk.status == flt.FAIL:
                    removed.append({'symbol': s['symbol'], 'rule': chk.rule, 'detail': chk.detail})
                else:
                    kept.append(s)
            funnel.append({'stage': fn.__name__.replace('_', ' ').capitalize(), 'remaining': len(kept),
                           'removed': len(stocks) - len(kept)})
            stocks = kept

    progress('Applying liquidity, surveillance and pump filters')
    apply(flt.PRICE_RULES)

    progress(f'Loading fundamentals for {len(stocks)} survivors')
    def load_fundamentals(s):
        sym = f"{s['symbol']}.NS"
        try:
            info = provider.info(sym)
        except Exception:
            info = {}
        try:
            fin = provider.financials(sym) if hasattr(provider, 'financials') else {}
        except Exception as exc:
            logger.info('no financials for %s: %s', sym, exc)
            fin = {}
        return info, fin
    for s, (info, fin) in zip(stocks, _parallel(load_fundamentals, stocks, workers)):
        s['info'], s['financials'] = info, fin

    progress('Applying governance, balance-sheet and value-trap filters')
    apply(flt.FUNDAMENTAL_RULES)
    cheap = flt.cheap_pe_by_industry(stocks, thresholds)
    apply([flt.value_trap], label_fn=lambda fn, s: fn(s, cheap.get(s.get('industry') or '')))

    progress('Scoring signal families')
    rows = []
    for s in stocks:
        rows.append({'symbol': s['symbol'], 'name': s['name'], 'industry': s['industry'],
                     'components': fam.raw_components(s), 'traded_value': flt.median_traded_value(s),
                     'market_cap': (s.get('info') or {}).get('marketCap'),
                     'checks': [c.to_dict() for c in s['checks']], '_stock': s})
    fam.score_families(rows)
    ranked = rnk.rank(rows, top_n=top_n)

    progress('Adding stop levels and the engine view for the top picks')
    def finish(r):
        s = r.pop('_stock')
        out = {k: v for k, v in r.items() if k != 'components'}
        out['components'] = {k: (None if v is None else round(float(v), 4)) for k, v in r['components'].items()}
        out['signals'] = _signals(r)
        out['risk'] = rnk.stop_and_gaps(s['history'])
        out['not_checked'] = [c['rule'] for c in out['checks'] if c['status'] == flt.UNKNOWN]
        out['engine'] = _engine_view(f"{r['symbol']}.NS", provider) if with_engine else None
        out['chart'] = _chart_series(s)
        return out
    top = _parallel(finish, ranked['top'], min(workers, 4))
    near = [{'symbol': r['symbol'], 'name': r['name'], 'industry': r['industry'], 'families': r['families'],
             'composite': r['judgement']['composite'], 'reasons': r['judgement']['reasons']} for r in ranked['near_misses']]

    bt = None
    if with_backtest:
        progress('Checking the price signals against random baskets')
        try:
            bt = screen_backtest.run({s: h for s, h in histories.items() if h is not None and len(h)},
                                     dict(zip(universe['symbol'], universe['industry'])), thresholds, top_n=top_n)
        except Exception as exc:
            logger.warning('screen backtest failed: %s', exc)

    last_dates = [h.index[-1] for h in histories.values() if h is not None and len(h)]
    families_info = [{'key': k, **v, 'scored': sum(1 for r in rows if r['families'].get(k) is not None)}
                     for k, v in fam.FAMILIES.items()]
    return {
        'generated_at': datetime.now().isoformat(timespec='seconds'),
        'as_of': max(last_dates).strftime('%Y-%m-%d') if last_dates else None,
        'index': index, 'universe_count': int(len(universe)), 'thresholds': asdict(thresholds),
        'funnel': funnel, 'coverage': [{'rule': rule, **counts} for rule, counts in coverage.items()],
        'families': families_info,
        'rules': {'agree_at': rnk.AGREE, 'veto_below': rnk.VETO, 'min_families': rnk.MIN_FAMILIES,
                  'stop': f'price x exp(-{rnk.STOP_K} x daily volatility x sqrt({rnk.STOP_HORIZON}))'},
        'top': top, 'also_kept_count': len(ranked['also_kept']), 'near_misses': near,
        'survivors_count': len(rows), 'removed': removed,
        'delivery_sessions': int(bhav_all['date'].nunique()) if len(bhav_all) else 0,
        'governance_file_used': bool(governance),
        'backtest': bt,
        'disclaimer': ('Research, not investment advice. No screen predicts winners; it can only improve the odds '
                       'over picking at random, and the check below says whether it has. ' + plain_language.DISCLAIMER),
    }
