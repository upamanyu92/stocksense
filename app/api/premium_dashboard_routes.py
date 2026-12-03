"""
Home and Portfolio pages, and the market indices shown in the top bar and on Home.

    GET /premium                       Home: market pulse, portfolio snapshot, watchlist, quick report card
    GET /portfolio                     Portfolio: holdings at today's prices, trades, allocation, risk, AI review
    GET /api/dashboard/market-indices  NIFTY 50, SENSEX and BANK NIFTY: latest close, change and recent closes
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from flask import Blueprint, jsonify, render_template
from flask_login import current_user, login_required

from app.quant.market_data import get_provider
from app.quant.quotes import snapshot

logger = logging.getLogger(__name__)

premium_dashboard_bp = Blueprint('premium_dashboard', __name__)

MARKET_INDICES = (
    ('NIFTY 50', '^NSEI'),
    ('SENSEX', '^BSESN'),
    ('BANK NIFTY', '^NSEBANK'),
)
SPARKLINE_DAYS = 30


@premium_dashboard_bp.route('/premium')
@login_required
def premium_dashboard():
    return render_template('premium_dashboard.html', username=current_user.username)


@premium_dashboard_bp.route('/portfolio')
@login_required
def portfolio_page():
    return render_template('portfolio.html', username=current_user.username)


def _index_snapshot(provider, name: str, symbol: str) -> dict:
    """One index in the shape the pages use. ``available`` is False (and no numbers) when there is no data."""
    q = snapshot(provider, symbol, SPARKLINE_DAYS, name=name)
    return {'name': name, 'symbol': symbol, 'type': 'index', 'available': q['available'], 'value': q['price'],
            'change': q['change'], 'p_change': q['change_pct'], 'as_of': q['as_of'], 'spark': q['spark']}


@premium_dashboard_bp.route('/api/dashboard/market-indices', methods=['GET'])
@login_required
def market_indices():
    try:
        provider = get_provider()
        with ThreadPoolExecutor(max_workers=len(MARKET_INDICES)) as pool:
            data = list(pool.map(lambda pair: _index_snapshot(provider, *pair), MARKET_INDICES))
        return jsonify({'success': True, 'indices': data})
    except Exception as e:
        logger.error(f"Error fetching market indices: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to fetch market indices'}), 500
