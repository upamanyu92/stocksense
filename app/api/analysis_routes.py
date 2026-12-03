"""
Stock report card API and the beginner-friendly "Learn" page.

    GET /learn                              page
    GET /api/analyze/<symbol>?horizon=medium     full report (template explanation, fast)
    GET /api/analyze/<symbol>/explain?horizon=   Claude-written explanation (slower; falls back to template)
    GET /api/analyze/<symbol>/news               recent headlines, sorted and explained by Claude
    GET /api/analyze/compare?symbols=TCS,INFY    side-by-side summary (up to 5)
    GET /api/analyze/glossary                    plain-language dictionary
    GET /api/analyze/method                      how the engine was tested
    GET /api/analyze/llm-status                  Claude CLI availability
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, Tuple

from flask import Blueprint, jsonify, render_template, request
from flask_login import login_required

from app.ai import news_briefing, report_explainer
from app.quant import plain_language
from app.quant.engine import analyze, how_we_know
from app.quant.market_data import MarketDataError, get_provider
from app.quant.scoring import DEFAULT_HORIZON, HORIZONS

logger = logging.getLogger(__name__)

analysis_bp = Blueprint('analysis', __name__)

_REPORT_TTL = 600
_reports: Dict[Tuple[str, str], Tuple[float, Dict[str, Any]]] = {}
_reports_lock = threading.Lock()
_NEWS_TTL = 900
_briefings: Dict[str, Tuple[float, Dict[str, Any]]] = {}


HORIZON_ERROR = f"horizon must be one of: {', '.join(HORIZONS)}"
COMPARE_COUNT_ERROR = 'Give between 2 and 5 symbols, separated by commas.'
BAD_REQUEST_MESSAGES = {m: m for m in (HORIZON_ERROR, COMPARE_COUNT_ERROR)}


class BadRequest(Exception):
    """A request problem whose message is written here, so it is safe to show the user."""


def _horizon() -> str:
    h = (request.args.get('horizon') or DEFAULT_HORIZON).lower()
    if h not in HORIZONS:
        raise BadRequest(HORIZON_ERROR)
    return h


def _no_data_message(symbol: str) -> str:
    sym = ''.join(c for c in symbol.strip().upper() if c.isalnum() or c in '.-&_')[:20] or 'that symbol'
    return (f'Could not find enough price history for {sym}. Check the symbol (e.g. RELIANCE, TCS, INFY); '
            'very new listings need at least 60 trading days.')


def _cached_report(symbol: str, horizon: str) -> Dict[str, Any]:
    key = (symbol.strip().upper(), horizon)
    now = time.time()
    with _reports_lock:
        hit = _reports.get(key)
        if hit and hit[0] > now:
            return hit[1]
    report = analyze(symbol, horizon=horizon, explain=True)
    with _reports_lock:
        if len(_reports) > 200:
            _reports.clear()
        _reports[key] = (now + _REPORT_TTL, report)
    return report


def _error(exc: Exception, symbol: str = ''):
    """JSON error response. Exception text is only logged, never sent: upstream errors can carry internals."""
    if isinstance(exc, BadRequest):
        return jsonify({'success': False, 'error': BAD_REQUEST_MESSAGES.get(exc.args[0], 'Bad request.')}), 400
    if isinstance(exc, MarketDataError):
        logger.info('no market data for %s: %s', symbol, exc)
        return jsonify({'success': False, 'error': _no_data_message(symbol)}), 404
    logger.error('analysis failed: %s', exc, exc_info=True)
    return jsonify({'success': False, 'error': 'Analysis failed. Please try again in a moment.'}), 500


@analysis_bp.route('/learn')
@login_required
def learn_page():
    return render_template('learn.html')


@analysis_bp.route('/api/analyze/glossary', methods=['GET'])
@login_required
def glossary():
    return jsonify({'success': True, 'terms': [{'key': k, **v} for k, v in plain_language.GLOSSARY.items()]})


@analysis_bp.route('/api/analyze/method', methods=['GET'])
@login_required
def method():
    return jsonify({'success': True, **how_we_know(), 'disclaimer': plain_language.DISCLAIMER})


@analysis_bp.route('/api/analyze/llm-status', methods=['GET'])
@login_required
def llm_status():
    from app.ai import get_claude_cli
    return jsonify({'success': True, **get_claude_cli().status()})


@analysis_bp.route('/api/analyze/compare', methods=['GET'])
@login_required
def compare():
    try:
        horizon = _horizon()
        symbols = [s for s in (request.args.get('symbols') or '').split(',') if s.strip()]
        if not 2 <= len(symbols) <= 5:
            raise BadRequest(COMPARE_COUNT_ERROR)
        rows, errors = [], []
        for sym in symbols:
            try:
                r = _cached_report(sym, horizon)
            except MarketDataError as exc:
                logger.info('compare: no market data for %s: %s', sym, exc)
                errors.append({'symbol': sym.strip().upper(), 'error': _no_data_message(sym)})
                continue
            rows.append({
                'symbol': r['symbol'], 'ticker': r['ticker'], 'name': r['name'], 'price': r['price'],
                'score': r['score'], 'risk': r.get('risk'), 'red_flags': len(r['red_flags']),
                'pillars': {p['key']: {'score': p['score'], 'grade': p['grade']} for p in r['pillars']},
            })
        return jsonify({'success': True, 'horizon': horizon, 'stocks': rows, 'errors': errors,
                        'disclaimer': plain_language.DISCLAIMER})
    except Exception as exc:
        return _error(exc)


@analysis_bp.route('/api/analyze/<symbol>', methods=['GET'])
@login_required
def analyze_symbol(symbol: str):
    try:
        return jsonify({'success': True, 'report': _cached_report(symbol, _horizon())})
    except Exception as exc:
        return _error(exc, symbol)


@analysis_bp.route('/api/analyze/<symbol>/explain', methods=['GET'])
@login_required
def explain_symbol(symbol: str):
    """Claude rewrite of the explanation. Slow (an LLM call), so the page asks for it separately."""
    try:
        report = _cached_report(symbol, _horizon())
        ai = report_explainer.claude_explanation(report)
        return jsonify({'success': True, 'explanation': ai or report['explanation'],
                        'ai_used': ai is not None})
    except Exception as exc:
        return _error(exc, symbol)


@analysis_bp.route('/api/analyze/<symbol>/news', methods=['GET'])
@login_required
def news_symbol(symbol: str):
    """Recent headlines sorted by relevance and explained by Claude (template list without the CLI)."""
    try:
        report = _cached_report(symbol, _horizon())
        key = report['symbol']
        now = time.time()
        with _reports_lock:
            hit = _briefings.get(key)
        if hit and hit[0] > now:
            return jsonify({'success': True, **hit[1]})
        provider = get_provider()
        headlines = provider.news(key) if hasattr(provider, 'news') else []
        result = news_briefing.briefing(headlines, report['name'], report['ticker'], report.get('sector'))
        with _reports_lock:
            if len(_briefings) > 200:
                _briefings.clear()
            _briefings[key] = (now + _NEWS_TTL, result)
        return jsonify({'success': True, **result})
    except Exception as exc:
        return _error(exc, symbol)
