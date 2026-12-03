import pathlib
import re

from app.ai.chat import LLMChatService
from tests.helpers import FakeRunner, fake_cli


def test_structured_reply_drives_intent_and_symbols():
    structured = {'reply': 'Fetching the report card for TCS.', 'intent': 'analyze', 'action': 'analyze_stock',
                  'symbols': ['tcs.ns'], 'prediction_scope': 'single'}
    runner = FakeRunner(structured=structured)
    svc = LLMChatService(llm=fake_cli(runner))
    out = svc.process_user_message('is tcs a good company?', context={'watchlist': ['INFY']})
    assert out['source'] == 'claude'
    assert out['action'] == 'analyze_stock'
    assert out['entities']['symbols'] == ['TCS']
    prompt = runner.calls[-1]['input']
    assert "User's watchlist: INFY" in prompt and 'is tcs a good company?' in prompt


def test_unknown_action_is_dropped():
    structured = {'reply': 'hi', 'intent': 'general', 'action': None, 'symbols': [], 'prediction_scope': 'single'}
    out = LLMChatService(llm=fake_cli(FakeRunner(structured=structured))).process_user_message('hello')
    assert out['action'] is None and out['entities'] == {}


def test_offline_fallback_when_cli_missing():
    svc = LLMChatService(llm=fake_cli(FakeRunner(), enabled=False))
    out = svc.process_user_message('What is the price of RELIANCE?')
    assert out['success'] is True and out['source'] == 'offline'
    assert out['action'] == 'get_stock_price'
    assert out['entities']['symbols'] == ['RELIANCE']


def test_offline_fallback_when_cli_errors():
    out = LLMChatService(llm=fake_cli(FakeRunner(is_error=True))).process_user_message('add INFY to my watchlist')
    assert out['source'] == 'offline' and out['action'] == 'add_watchlist'
    assert out['entities']['symbols'] == ['INFY']


def test_no_other_llm_providers_remain():
    """Claude CLI is the only LLM backend: no Ollama, Gemini or OpenAI imports in the app."""
    root = pathlib.Path(__file__).resolve().parents[2] / 'app'
    pattern = re.compile(r'^\s*(import|from)\s+(ollama|openai|google\.genai|google\.generativeai|google)\b', re.M)
    offenders = [str(p) for p in root.rglob('*.py') if pattern.search(p.read_text(encoding='utf-8'))]
    assert offenders == []


def test_data_reply_with_invented_number_is_replaced():
    """For data questions the app supplies the numbers; a price Claude made up never reaches the user."""
    structured = {'reply': 'RELIANCE is trading at ₹2,947 right now.', 'intent': 'check_price',
                  'action': 'get_stock_price', 'symbols': ['RELIANCE'], 'prediction_scope': 'single'}
    out = LLMChatService(llm=fake_cli(FakeRunner(structured=structured))).process_user_message('price of reliance?')
    assert '2,947' not in out['response'] and out['action'] == 'get_stock_price'
