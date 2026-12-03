"""
StockSense analysis engine — one call turns a ticker into a report card.

    report = analyze('RELIANCE', horizon='medium', explain=True)

Pipeline:
    market data -> causal features -> six pillar scores -> red flags
    -> probabilistic outlook -> walk-forward track record
    -> plain-language explanation (deterministic template)

Everything here is calculation: no AI is called. Claude's friendlier rewrite of the explanation is a separate
step in ``app/ai/report_explainer.py`` that reads this report.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime
from typing import Any, Dict, List, Optional

import pandas as pd

from app.quant import backtest, calibration, events, outlook, plain_language, scoring
from app.quant.features import build_feature_frame
from app.quant.market_data import (BENCHMARK_NAME, MarketDataError, StockData, get_provider,
                                      resolve_symbol)

logger = logging.getLogger(__name__)

ENGINE_VERSION = '2.1'


def _row_dict(features: pd.DataFrame) -> Dict[str, Any]:
    return features.iloc[-1].to_dict()


def red_flags(row: Dict[str, Any], info: Dict[str, Any], history_days: int, last_date: pd.Timestamp) -> List[Dict[str, str]]:
    flags: List[Dict[str, str]] = []
    num = scoring.num

    def add(severity, title, text):
        flags.append({'severity': severity, 'title': title, 'text': text})

    price = num(row.get('close'))
    if price is not None and price < 20:
        add('high', 'Penny stock', f'The share price is under ₹20 (₹{price:.2f}). Very cheap shares are easier to manipulate and often very risky.')
    tv = num(row.get('traded_value60'))
    if tv is not None and tv < 1e7:
        add('high', 'Hard to sell', 'Less than ₹1 crore of shares trade on an average day, so you may not be able to sell quickly at a fair price.')
    vol = num(row.get('vol252'))
    if vol is not None and vol > 0.60:
        add('high', 'Extremely bumpy', f'Yearly volatility is {vol * 100:.0f}% — big swings up and down are normal for this stock.')
    mdd = num(row.get('mdd252'))
    if mdd is not None and mdd < -0.40:
        add('medium', 'Big recent fall', f'It fell {abs(mdd) * 100:.0f}% from a peak within the last year.')
    eps = num(info.get('trailingEps'))
    if eps is not None and eps <= 0:
        add('high', 'Loss-making', 'The company lost money over the last year.')
    de = num(info.get('debtToEquity'))
    if de is not None and not scoring.is_financial(info) and de / 100 > 2:
        add('medium', 'Heavy debt', f'It has borrowed {de / 100:.1f}× its owners\' money. High debt hurts when business slows.')
    rsi = num(row.get('rsi14'))
    if rsi is not None and rsi >= 80:
        add('medium', 'Overheated', f'RSI is {rsi:.0f}. After such sharp rises, prices often fall back for a while.')
    sma50, sma200 = num(row.get('sma50')), num(row.get('sma200'))
    if price and sma50 and sma200 and price < sma200 and sma50 < sma200:
        add('medium', 'In a downtrend', 'The price is below its 200-day average and the trend lines point down.')
    if history_days < 252:
        add('medium', 'Short history', f'Only {history_days} trading days of prices (recently listed?). Scores are less reliable.')
    stale_days = (pd.Timestamp(datetime.now().date()) - last_date).days
    if stale_days > 7:
        add('high', 'No recent trades', f'The last price is {stale_days} days old. Trading may be suspended.')
    return flags


def risk_summary(row: Dict[str, Any], outlook_rows: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Plain risk level — the most predictable thing about a stock."""
    vol = scoring.num(row.get('vol252'))
    stab = scoring.score_stability(row).score
    if vol is None:
        return None
    level = 'Low' if vol < 0.22 else ('Medium' if vol < 0.32 else ('High' if vol < 0.45 else 'Very high'))
    year = next((o for o in outlook_rows if o['days'] == 252), None)
    bad_year = (year['range_90'][0] / year['price_now'] - 1) if year else None
    text = f'Risk level: {level}. On a typical day the price moves about {vol / 252 ** 0.5 * 100:.1f}%.'
    if bad_year is not None:
        text += (f' In a bad year (1 in 20 chance) it could be about {abs(bad_year) * 100:.0f}% lower than today'
                 if bad_year < 0 else ' Even in a bad year the range stays above today\'s price, but that is not guaranteed')
        text += ' — only invest money you could leave alone through a fall like that.'
    return {'level': level, 'annual_volatility': round(vol, 4), 'stability_score': None if stab is None else round(stab),
            'bad_year_change': None if bad_year is None else round(bad_year, 4), 'plain': text}


def how_we_know() -> Dict[str, Any]:
    s = calibration.STUDY
    return {
        'study': s,
        'plain': [
            f"We tested this method on {s['stocks']} NSE stocks over {s['period']} ({s['observations']:,} checks).",
            f"Likely ranges: the 2-out-of-3 range caught the real price {s['range68_out_of_sample'][0] * 100:.0f}-"
            f"{s['range68_out_of_sample'][1] * 100:.0f}% of the time, and the 9-out-of-10 range "
            f"{s['range90_out_of_sample'][0] * 100:.0f}-{s['range90_out_of_sample'][1] * 100:.0f}% — on stocks the method was not tuned on.",
            f"Risk: stocks with low stability scores went on to swing about {s['low_vs_high_stability_future_vol'][0] * 100:.0f}% a year "
            f"vs {s['low_vs_high_stability_future_vol'][1] * 100:.0f}% for high scores. Risk is fairly predictable.",
            f"Results days: before we accounted for them, weeks with quarterly results caught the price only "
            f"{s['results_week_coverage_before'][0] * 100:.0f}% of the time instead of 68%. Widening those weeks by how much "
            f"each stock moved on its past results brought it to {s['results_week_coverage_after'][0] * 100:.0f}%, "
            f"tested on 2022-2026 after fitting on earlier years.",
            'Direction: chart patterns and recent momentum did NOT reliably predict whether a single stock would rise or '
            'fall over the next 1-6 months. Nobody can do that consistently — be wary of anyone who claims to.',
            'So the score is a health check (trend, risk, business quality, price tag), not a prediction.',
        ],
    }


def analyze(symbol: str, horizon: str = scoring.DEFAULT_HORIZON, explain: bool = True,
            include_backtest: bool = True, provider=None) -> Dict[str, Any]:
    if horizon not in scoring.HORIZONS:
        raise ValueError(f"horizon must be one of {', '.join(scoring.HORIZONS)}")
    yahoo = resolve_symbol(symbol)
    data: StockData = (provider or get_provider()).load(yahoo)
    history = data.history
    if len(history) < 60:
        raise MarketDataError(f'Only {len(history)} days of price data for {yahoo}; at least 60 are needed.')

    features = build_feature_frame(history, data.benchmark)
    results = events.build_profile(features, getattr(data, 'results_dates', None))
    row = _row_dict(features)
    info = data.info or {}

    pillars = {
        'trend': scoring.score_trend(row),
        'momentum': scoring.score_momentum(row),
        'stability': scoring.score_stability(row),
        'quality': scoring.score_quality(info),
        'valuation': scoring.score_valuation(info),
        'liquidity': scoring.score_liquidity(row, info),
    }
    weights = scoring.HORIZONS[horizon]['weights']
    total, coverage = scoring.composite(pillars, horizon)
    flags = red_flags(row, info, len(history), history.index[-1])
    verdict = scoring.verdict(total, any(f['severity'] == 'high' for f in flags))

    price = float(history['Close'].iloc[-1])
    prev = float(history['Close'].iloc[-2]) if len(history) > 1 else price
    report: Dict[str, Any] = {
        'symbol': yahoo,
        'ticker': yahoo.split('.')[0],
        'exchange': 'BSE' if yahoo.endswith('.BO') else ('NSE' if yahoo.endswith('.NS') else None),
        'name': info.get('longName') or info.get('shortName') or yahoo,
        'sector': info.get('sector'),
        'industry': info.get('industry'),
        'currency': info.get('currency') or 'INR',
        'price': round(price, 2),
        'change_1d_pct': round((price / prev - 1) * 100, 2) if prev else None,
        'as_of': history.index[-1].strftime('%Y-%m-%d'),
        'history_days': int(len(history)),
        'benchmark': BENCHMARK_NAME,
        'horizon': {'key': horizon, 'label': scoring.HORIZONS[horizon]['label'], 'who': scoring.HORIZONS[horizon]['who']},
        'score': verdict,
        'data_coverage': round(coverage, 2),
        'pillars': [pillars[k].to_dict(weights[k]) for k in weights],
        'red_flags': flags,
        'outlook': outlook.build_outlook(features, results=results),
        'results_calendar': events.summary(features, results),
        'track_record': None,
        'engine_version': ENGINE_VERSION,
        'generated_at': datetime.now().isoformat(timespec='seconds'),
        'disclaimer': plain_language.DISCLAIMER,
    }
    report['risk'] = risk_summary(row, report['outlook'])
    report['how_we_know'] = how_we_know()
    if coverage < 0.6:
        report['red_flags'].append({'severity': 'medium', 'title': 'Missing data',
                                    'text': f'Only {coverage * 100:.0f}% of the scoring inputs were available, so treat the score with extra caution.'})

    if include_backtest:
        try:
            report['track_record'] = backtest.walk_forward(features, horizon, scoring.HORIZONS[horizon]['backtest_days'],
                                                           results=results)
        except Exception as exc:  # the report is still useful without it
            logger.warning('backtest failed for %s: %s', yahoo, exc)

    report['glossary'] = plain_language.glossary_for(report)
    if explain:
        report['explanation'] = plain_language.template_explanation(report)
    return report


def quick_forecast(symbol: str, provider=None) -> Dict[str, Any]:
    """Next-trading-day forecast in the legacy ``predict_with_details`` shape.

    ``predicted_price`` is the median of the 1-day outlook (close to today's
    price — the honest answer for one day). ``confidence`` is a reliability
    score: data coverage plus how well this method's ranges have covered real
    prices on this stock.
    """
    yahoo = resolve_symbol(symbol)
    data = (provider or get_provider()).load(yahoo)
    features = build_feature_frame(data.history, data.benchmark)
    results = events.build_profile(features, getattr(data, 'results_dates', None))
    fc = outlook.forecast_one(features, 1, results=results)
    if fc is None:
        raise MarketDataError(f'Not enough data to forecast {yahoo}')
    row = _row_dict(features)
    pillars = {
        'trend': scoring.score_trend(row), 'momentum': scoring.score_momentum(row),
        'stability': scoring.score_stability(row), 'quality': scoring.score_quality(data.info or {}),
        'valuation': scoring.score_valuation(data.info or {}), 'liquidity': scoring.score_liquidity(row, data.info or {}),
    }
    total, coverage = scoring.composite(pillars, 'short')
    track = backtest.walk_forward(features, 'short', 21, step=10, results=results)
    calib = 0.5
    if track:
        calib = max(0.0, 1 - 2.5 * abs(track['range68_coverage'] - 0.68))
    confidence = round(min(0.95, 0.35 + 0.35 * coverage + 0.25 * calib), 3)
    decision = 'accept' if confidence >= 0.75 else ('caution' if confidence >= 0.55 else 'reject')
    move = fc['median_price'] / fc['price_now'] - 1
    reasoning = (
        f'Score {total:.0f}/100 (short-term view). Next-day likely range '
        f'₹{fc["range_68"][0]:,.2f}–₹{fc["range_68"][1]:,.2f}; chance of a higher close about '
        f'{fc["prob_up"] * 100:.0f}%. Expected move {move * 100:+.2f}%.'
    ) if total is not None else 'Insufficient data for a full score.'
    return {
        'symbol': yahoo,
        'current_price': round(fc['price_now'], 2),
        'predicted_price': round(fc['median_price'], 2),
        'prediction_interval': [round(v, 2) for v in fc['range_90']],
        'prob_up': round(fc['prob_up'], 3),
        'daily_sigma': round(math.log(fc['range_68'][1] / fc['median_price']), 5),
        'confidence': confidence,
        'decision': decision,
        'score': None if total is None else round(total),
        'reasoning': reasoning,
        'model': f'stocksense-engine-{ENGINE_VERSION}',
    }
