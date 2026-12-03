"""
The AI layer: every use of Claude (local CLI) lives here, and only for analysis and writing.

  report_explainer      friendlier wording of a report card
  news_briefing         sorts and explains recent headlines
  portfolio_commentary  explains calculated portfolio facts
  chat, assistant       understands chat messages; the app runs the action and supplies the numbers

Rules (checked by tests/test_layers.py):
  * Claude never calculates. Every number comes from ``app/quant``, which never imports this package.
  * Every Claude output that reaches a user passes ``grounding.ungrounded_numbers`` or falls back to
    deterministic text from ``app/quant``.
"""
from app.ai.claude_cli import (  # noqa: F401
    ClaudeCLI,
    ClaudeCLIError,
    ClaudeCLISettings,
    ClaudeCLIUnavailable,
    LLMResult,
    get_claude_cli,
    set_claude_cli,
)
