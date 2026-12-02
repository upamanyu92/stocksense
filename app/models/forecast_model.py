"""
Next-day forecast in the legacy ``predict_with_details`` shape.

Replaces ``ollama_model`` / ``gemini_model``. The numbers come from the
StockSense analysis engine (calibrated drift + volatility), not from an LLM:
an LLM asked for "tomorrow's price" produces an uncalibrated guess.
"""
import logging
from typing import Any, Dict

from app.quant.engine import quick_forecast

logger = logging.getLogger(__name__)


def predict_with_details(symbol: str) -> Dict[str, Any]:
    """Return ``predicted_price``, ``confidence``, ``decision`` and ``reasoning`` for ``symbol``.

    Never raises: on failure returns a zero-confidence ``reject`` result, like the old LLM wrappers.
    """
    try:
        return quick_forecast(symbol)
    except Exception as exc:
        logger.error('Forecast failed for %s: %s', symbol, exc)
        return {
            'predicted_price': 0.0,
            'confidence': 0.0,
            'decision': 'reject',
            'reasoning': f'Forecast error: {exc}',
        }
