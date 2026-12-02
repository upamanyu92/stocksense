from app.quant.pipeline.ensemble_agent import EnsembleAgent
from tests.helpers import make_history


def test_ensemble_predicts_near_last_price_with_calibrated_interval():
    hist = make_history(n=400, seed=21)
    agent = EnsembleAgent()
    agent.model_weights = {'transformer': 0.6, 'lstm': 0.4}   # legacy keys from AdaptiveLearningAgent are ignored
    out = agent.predict('TEST', data=hist)
    last = float(hist['Close'].iloc[-1])
    lo, hi = out['prediction_interval']
    assert lo < out['prediction'] < hi
    assert abs(out['prediction'] / last - 1) < 0.02
    assert {m['model_type'] for m in out['model_details']} == {'drift', 'trend', 'mean_revert'}
    assert 0.4 <= out['confidence'] <= 0.95


def test_ensemble_methods():
    agent = EnsembleAgent()
    hist = make_history(n=300, seed=22)
    for method in ('average', 'voting', 'weighted_average'):
        agent.set_ensemble_method(method)
        assert agent.predict('TEST', data=hist)['ensemble_method'] == method
