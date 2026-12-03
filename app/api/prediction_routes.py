"""
Prediction API routes for stock prediction operations
"""
import logging
import queue
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from flask import Blueprint, jsonify, request
from flask_login import login_required

from app.db.db_executor import fetch_quotes_batch
from app.services.prediction_service import prediction_executor
from app.utils.websocket_manager import websocket_manager
from app.db.services.prediction_service import PredictionService

prediction_bp = Blueprint('prediction', __name__, url_prefix='/api/predictions')

# Queue for prediction status updates
status_queue = queue.Queue()


@prediction_bp.route('/', methods=['GET'], strict_slashes=False)
def get_predictions():
    """Get top stock predictions with pagination"""
    logging.info("Fetching top stock predictions")
    page = int(request.args.get('page', 1))
    page_size = int(request.args.get('page_size', 2000))
    
    result = PredictionService.get_top_predictions(page, page_size)
    logging.info(f"Found {len(result['predictions'])} predictions (page {page})")
    
    return jsonify(result), 200


@prediction_bp.route('/trigger', methods=['POST'])
def trigger_prediction():
    """Trigger batch prediction process for all stocks"""
    logging.info("Starting batch prediction process")
    status_queue.put("Starting batch prediction process...")
    websocket_manager.emit_prediction_progress({
        'status': 'started',
        'message': 'Starting batch prediction process...',
        'timestamp': datetime.now().isoformat()
    })
    
    offset = 0
    batch_size = 3

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = []
        while True:
            batch = fetch_quotes_batch(batch_size, offset)
            if len(batch) == 0:
                msg = f"No more batches to process, finished at {datetime.now()}"
                logging.info(msg)
                status_queue.put(msg)
                websocket_manager.emit_prediction_progress({
                    'status': 'completed',
                    'message': msg,
                    'timestamp': datetime.now().isoformat()
                })
                break
            else:
                for quote in batch:
                    company_name = getattr(quote, 'company_name', 'Unknown')
                    msg = f"Processing prediction for: {company_name}"
                    logging.info(f"{msg} [Thread: {threading.current_thread().name}]")
                    status_queue.put(msg)
                    websocket_manager.emit_prediction_progress({
                        'status': 'processing',
                        'company_name': company_name,
                        'message': msg,
                        'timestamp': datetime.now().isoformat()
                    })
                    # quote is a StockQuote dataclass, convert to dict
                    from dataclasses import asdict
                    futures.append(executor.submit(prediction_executor, asdict(quote)))
                    status_queue.put(f"Running prediction_executor for: {company_name}")

            for future in as_completed(futures):
                try:
                    _ = future.result()  # Result not used, just ensuring completion
                except Exception as e:
                    err_msg = f"Error during prediction: {str(e)}"
                    logging.error(err_msg, exc_info=True)
                    status_queue.put(err_msg)
                    websocket_manager.emit_prediction_progress({
                        'status': 'error',
                        'message': err_msg,
                        'timestamp': datetime.now().isoformat()
                    })

            offset += batch_size

    status_queue.put("Predictions triggered and data stored to DB")
    websocket_manager.emit_prediction_progress({
        'status': 'completed',
        'message': 'All predictions completed and stored to DB',
        'timestamp': datetime.now().isoformat()
    })
    return jsonify({'message': 'Predictions triggered and data stored to DB'}), 200


@prediction_bp.route('/stock/<security_id>', methods=['GET'])
def get_stock_prediction(security_id):
    """Get prediction for a specific stock"""
    try:
        result = PredictionService.get_prediction_by_security_id(security_id)
        if result:
            return jsonify({'success': True, 'prediction': result}), 200
        else:
            return jsonify({'success': False, 'message': 'No prediction found'}), 404
    except Exception as e:
        logging.error(f"Error fetching prediction: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@prediction_bp.route('/trigger_single', methods=['POST'])
@login_required
def trigger_single_prediction():
    """Trigger prediction for a single stock by symbol or company name"""
    data = request.get_json()
    stock_symbol = data.get('stock_symbol')
    company_name = data.get('company_name')
    
    if not stock_symbol and not company_name:
        return jsonify({'success': False, 'error': 'Stock symbol or company name required'}), 400
    
    logging.info(f"Starting single stock prediction for: {stock_symbol or company_name}")
    
    try:
        # Find the stock in the database
        from app.db.db_executor import fetch_one
        
        if stock_symbol:
            row = fetch_one('SELECT * FROM stock_quotes WHERE security_id = ? OR scrip_code = ? OR stock_symbol = ?', 
                         (stock_symbol, stock_symbol, stock_symbol))
        else:
            row = fetch_one('SELECT * FROM stock_quotes WHERE company_name = ?', (company_name,))
        
        if not row:
            return jsonify({'success': False, 'error': 'Stock not found'}), 404
        
        # Emit start status
        websocket_manager.emit_prediction_progress({
            'status': 'started',
            'company_name': row.get('company_name'),
            'security_id': row.get('security_id'),
            'message': f"Starting prediction for {row.get('company_name')}",
            'timestamp': datetime.now().isoformat()
        })
        
        # Run prediction in background thread
        def run_prediction(quote_dict):
            try:
                prediction_executor(quote_dict)
                websocket_manager.emit_prediction_progress({
                    'status': 'completed',
                    'company_name': quote_dict.get('company_name'),
                    'security_id': quote_dict.get('security_id'),
                    'message': f"Prediction completed for {quote_dict.get('company_name')}",
                    'timestamp': datetime.now().isoformat()
                })
            except Exception as e:
                logging.error(f"Error in prediction: {str(e)}", exc_info=True)
                websocket_manager.emit_prediction_progress({
                    'status': 'error',
                    'company_name': quote_dict.get('company_name'),
                    'security_id': quote_dict.get('security_id'),
                    'message': f"Error: {str(e)}",
                    'timestamp': datetime.now().isoformat()
                })
        
        thread = threading.Thread(target=run_prediction, args=(row,), daemon=True)
        thread.start()
        
        return jsonify({
            'success': True, 
            'message': f"Prediction started for {row.get('company_name')}",
            'company_name': row.get('company_name'),
            'security_id': row.get('security_id')
        }), 200
        
    except Exception as e:
        logging.error(f"Error triggering prediction: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500

