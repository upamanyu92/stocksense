"""
The calculation layer: prices, ranges, scores, risk, results days, track records, portfolio facts and the
prediction pipeline. Deterministic and AI-free: nothing here imports ``app.ai`` or runs Claude
(checked by tests/test_layers.py). ``app/ai`` reads these results and explains them.
"""
