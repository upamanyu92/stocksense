"""
Price streaming API routes for real-time stock price updates
"""
from flask import Blueprint, jsonify, request
from flask_login import login_required

from app.services.price_streamer import price_streamer

price_stream_bp = Blueprint('price_stream', __name__, url_prefix='/api/price_stream')


@price_stream_bp.route('/start', methods=['POST'])
@login_required
def start_price_streaming():
    """Start price streaming for specified symbols"""
    data = request.get_json()
    symbols = data.get('symbols', [])
    
    for symbol in symbols:
        price_streamer.add_symbol(symbol)
    
    if not price_streamer.streaming:
        price_streamer.start_streaming()
    
    return jsonify({
        'success': True,
        'message': f'Started streaming for {len(symbols)} symbols',
        'symbols': symbols
    }), 200


@price_stream_bp.route('/stop', methods=['POST'])
@login_required
def stop_price_streaming():
    """Stop price streaming for specified symbols"""
    data = request.get_json()
    symbols = data.get('symbols', [])
    
    for symbol in symbols:
        price_streamer.remove_symbol(symbol)
    
    return jsonify({
        'success': True,
        'message': f'Stopped streaming for {len(symbols)} symbols',
        'symbols': symbols
    }), 200

