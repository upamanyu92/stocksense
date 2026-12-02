"""
Agentic prediction system for autonomous stock prediction with enhanced accuracy.
"""
from app.quant.pipeline.base_agent import BaseAgent
from app.quant.pipeline.base_evaluative_agent import BaseEvaluativeAgent
from app.quant.pipeline.ensemble_agent import EnsembleAgent
from app.quant.pipeline.data_enrichment_agent import DataEnrichmentAgent
from app.quant.pipeline.adaptive_learning_agent import AdaptiveLearningAgent
from app.quant.pipeline.prediction_evaluator_agent import PredictionEvaluatorAgent
from app.quant.pipeline.outcome_evaluator_agent import OutcomeEvaluatorAgent
from app.quant.pipeline.prediction_coordinator import PredictionCoordinator

__all__ = [
    'BaseAgent',
    'BaseEvaluativeAgent',
    'EnsembleAgent',
    'DataEnrichmentAgent',
    'AdaptiveLearningAgent',
    'PredictionEvaluatorAgent',
    'OutcomeEvaluatorAgent',
    'PredictionCoordinator'
]
