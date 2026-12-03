# Prediction service entry point (StockSense analysis engine)
from datetime import datetime
import logging

from app.models.forecast_model import predict_with_details
from app.quant.pipeline.prediction_coordinator import PredictionCoordinator
from app.db.services.prediction_service import PredictionService
from app.db.data_models import Prediction

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize the agentic prediction coordinator
prediction_coordinator = PredictionCoordinator(min_confidence=0.6)

# WebSocket manager - will be set from main.py to avoid circular imports
websocket_manager = None

def set_websocket_manager(manager):
    """Set the websocket manager instance"""
    global websocket_manager
    websocket_manager = manager


def prediction_executor(data):
    try:
        stock_symbol = data.get('security_id')
        company_name = data.get('company_name')
        print(data)
        if stock_symbol:
            stock_symbol_yahoo = stock_symbol + '.BO'
            logging.info(f"prediction_executor: started for {stock_symbol_yahoo} at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            
            # Emit prediction start event
            if websocket_manager:
                websocket_manager.emit_prediction_progress({
                    'status': 'processing',
                    'company_name': company_name,
                    'security_id': stock_symbol,
                    'message': f'Processing prediction for {company_name}',
                    'timestamp': datetime.now().isoformat()
                })
            
            # Agentic prediction system on top of the StockSense analysis engine
            evaluation = None
            serving_action = 'proceed_with_caution'
            try:
                result = prediction_coordinator.predict(stock_symbol_yahoo, validate=True)
                predicted_price = result['prediction']
                confidence = result['confidence']
                decision = result['decision']
                evaluation = result.get('evaluation')
                serving_action = result.get('serving_action', serving_action)

                # Log agentic prediction details
                logging.info(f"Agentic prediction: {predicted_price:.2f}, Confidence: {confidence:.2f}, Decision: {decision}")
                logging.info(f"Recommendation: {result['recommendation']}")

                # Only use prediction if decision is 'accept' or 'caution'
                if decision == 'reject':
                    logging.warning(f"Prediction rejected due to low confidence. Using engine forecast fallback.")
                    forecast_result = predict_with_details(stock_symbol_yahoo)
                    predicted_price = forecast_result['predicted_price']
                    confidence = forecast_result['confidence']
                    decision = 'caution'
                    serving_action = 'proceed_with_caution'
                    evaluation = None
            except Exception as e:
                logging.error(f"Agentic prediction failed: {str(e)}. Falling back to engine forecast.")
                try:
                    forecast_result = predict_with_details(stock_symbol_yahoo)
                    predicted_price = forecast_result['predicted_price']
                    confidence = forecast_result['confidence']
                    decision = forecast_result.get('decision', 'caution')
                    serving_action = 'proceed_with_caution'
                    evaluation = None
                except Exception as fallback_e:
                    logging.error(f"Fallback engine forecast also failed: {str(fallback_e)}")
                    raise

            # Handle both string and float values for current_value
            current_value = data['current_value']
            if isinstance(current_value, str):
                current_price = float(current_value.replace(',', ''))
            else:
                current_price = float(current_value)
            
            # Create or update prediction using the service layer
            prediction = Prediction(
                company_name=data.get('company_name'),
                security_id=stock_symbol,
                current_price=current_price,
                predicted_price=predicted_price,
                prediction_date=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            )
            PredictionService.create(prediction)
            
            # Emit prediction complete event with results
            if websocket_manager:
                profit_percentage = ((predicted_price - current_price) / current_price) * 100
                websocket_manager.emit_prediction_update({
                    'company_name': company_name,
                    'security_id': stock_symbol,
                    'current_price': current_price,
                    'predicted_price': predicted_price,
                    'profit_percentage': profit_percentage,
                    'confidence': confidence if 'confidence' in locals() else 0.5,
                    'decision': decision if 'decision' in locals() else 'fallback',
                    'serving_action': serving_action,
                    'evaluation': evaluation,
                    'prediction_date': datetime.now().isoformat(),
                    'timestamp': datetime.now().isoformat()
                })
                
    except Exception as e:
        logging.error(f"Failed to update predictions: {str(e)}", exc_info=True)
        # Emit error event
        if websocket_manager:
            websocket_manager.emit_prediction_progress({
                'status': 'error',
                'company_name': data.get('company_name'),
                'security_id': data.get('security_id'),
                'message': f'Error processing prediction: {str(e)}',
                'timestamp': datetime.now().isoformat()
            })
