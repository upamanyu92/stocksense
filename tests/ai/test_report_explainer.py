"""Claude's rewrite of the report explanation: used only when every number in it is grounded."""
import pytest

from app.ai.grounding import ungrounded_numbers
from app.ai.report_explainer import claude_explanation
from app.quant.engine import analyze
from tests.helpers import FakeRunner, default_provider, fake_cli


@pytest.fixture()
def provider():
    return default_provider()


def test_grounding_check_rejects_invented_numbers():
    facts = {'price': 1349.1, 'findings': ['Return on equity is 9%', 'P/E is 22']}
    assert ungrounded_numbers({'s': 'Price ₹1,349 and P/E 22, ROE 9%, 2 out of 3 times'}, facts) == []
    assert ungrounded_numbers({'s': 'Target price ₹1,800 next month'}, facts) == [1800.0]


def _report(provider):
    return analyze('GOOD', provider=provider)


def test_claude_explanation_used_when_grounded(provider):
    report = _report(provider)
    ok = {'headline': f"Steady Growth Ltd scores {report['score']['value']}/100", 'simple_summary': 'Healthy business.',
          'good_points': ['Strong quality'], 'watch_outs': [], 'learning_tip': 'Compare with peers.'}
    out = claude_explanation(report, llm=fake_cli(FakeRunner(structured=ok)))
    assert out['source'] == 'claude' and out['headline'] == ok['headline']


def test_claude_explanation_rejected_when_it_invents_numbers(provider):
    report = _report(provider)
    bad = {'headline': 'Target ₹98,765 by March', 'simple_summary': 'x', 'good_points': [], 'watch_outs': [], 'learning_tip': 'x'}
    assert claude_explanation(report, llm=fake_cli(FakeRunner(structured=bad))) is None


def test_claude_explanation_none_when_cli_errors(provider):
    assert claude_explanation(_report(provider), llm=fake_cli(FakeRunner(is_error=True))) is None
