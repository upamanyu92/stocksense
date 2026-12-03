"""
Ensemble agent — combines simple, transparent statistical forecasters.

The old version asked a local LLM for a next-day price several times and
averaged the guesses. LLM price guesses are not calibrated, so this version
blends three deterministic models built on the StockSense analysis engine:

  drift        calibrated drift-and-volatility model (engine outlook median)
  trend        short EMA slope, damped to at most half a typical daily move
  mean_revert  small pull toward the 20-day average

The prediction interval comes from the engine's calibrated 90% range rather
than from disagreement between models.
"""
import math
from typing import Any, Dict

import numpy as np
import pandas as pd

from app.quant.pipeline.base_agent import BaseAgent
from app.quant import outlook
from app.quant.features import build_feature_frame
from app.quant.market_data import clean_history, get_provider, resolve_symbol

DEFAULT_WEIGHTS = {'drift': 0.6, 'trend': 0.25, 'mean_revert': 0.15}


class EnsembleAgent(BaseAgent):
    """Blend of statistical forecasters with calibrated uncertainty."""

    def __init__(self, name: str = "EnsembleAI", confidence_threshold: float = 0.7):
        super().__init__(name, confidence_threshold)
        self.ensemble_method = 'weighted_average'  # 'average', 'weighted_average', 'voting'
        self.model_weights: Dict[str, float] = {}

    def _history(self, symbol: str, data: Any) -> pd.DataFrame:
        if isinstance(data, pd.DataFrame) and 'Close' in data.columns and len(data) >= 30:
            return clean_history(data)
        return get_provider().history(resolve_symbol(symbol))

    def predict(self, symbol: str, data: Any = None) -> Dict[str, Any]:
        history = self._history(symbol, data)
        if len(history) < 30:
            raise ValueError(f"Not enough price history to predict {symbol}")

        features = build_feature_frame(history)
        fc = outlook.forecast_one(features, 1)
        if fc is None:
            raise ValueError(f"Could not estimate volatility for {symbol}")
        last = fc['price_now']
        sigma = fc['typical_daily_move']

        close = features['close']
        ema10 = close.ewm(span=10, adjust=False).mean()
        slope = float(ema10.iloc[-1] / ema10.iloc[-2] - 1) if len(ema10) > 1 else 0.0
        trend_move = max(-0.5 * sigma, min(0.5 * sigma, slope))
        sma20 = float(close.tail(20).mean())
        revert_move = max(-0.5 * sigma, min(0.5 * sigma, 0.1 * (sma20 / last - 1)))

        models = {
            'drift': fc['median_price'],
            'trend': last * (1 + trend_move),
            'mean_revert': last * (1 + revert_move),
        }
        weights = {k: float(self.model_weights.get(k, DEFAULT_WEIGHTS[k])) for k in models}
        final_prediction = self._combine_predictions(list(models.values()), list(weights.values()))

        # Confidence: how small the expected move is relative to its uncertainty is not
        # meaningful for one day, so use data sufficiency and volatility regime instead.
        data_factor = min(1.0, len(history) / 500)
        vol_factor = max(0.0, 1 - min(1.0, sigma * math.sqrt(252) / 0.8))
        confidence = round(0.45 + 0.3 * data_factor + 0.2 * vol_factor, 3)

        model_details = [
            {'model_type': name, 'prediction': float(pred), 'confidence': confidence,
             'decision': 'accept', 'reasoning': f'{name} model, weight {weights[name]:.2f}'}
            for name, pred in models.items()
        ]
        result = {
            'prediction': float(final_prediction),
            'confidence': float(confidence),
            'prediction_interval': (float(fc['range_90'][0]), float(fc['range_90'][1])),
            'ensemble_method': self.ensemble_method,
            'model_details': model_details,
            'num_models': len(models),
            'uncertainty': float(last * sigma),
        }
        self.log_decision("Ensemble prediction complete", {'symbol': symbol, 'result': result})
        return result

    def _combine_predictions(self, predictions, confidences) -> float:
        predictions = np.array(predictions, dtype=float)
        confidences = np.array(confidences, dtype=float)
        if self.ensemble_method == 'average':
            return float(np.mean(predictions))
        if self.ensemble_method == 'weighted_average':
            if np.sum(confidences) == 0:
                return float(np.mean(predictions))
            return float(np.sum(predictions * confidences / np.sum(confidences)))
        if self.ensemble_method == 'voting':
            return float(np.median(predictions))
        return float(np.mean(predictions))

    def get_confidence(self, prediction: Any, data: Any) -> float:
        if isinstance(prediction, dict):
            return prediction.get('confidence', 0.0)
        return 0.0

    def set_ensemble_method(self, method: str):
        valid_methods = ['average', 'weighted_average', 'voting']
        if method not in valid_methods:
            raise ValueError(f"Invalid method. Choose from: {valid_methods}")
        self.ensemble_method = method
        self.log_decision(f"Ensemble method changed to {method}", {})
