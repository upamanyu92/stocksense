import subprocess

import pytest

from app.ai import ClaudeCLI, ClaudeCLIError, ClaudeCLISettings, ClaudeCLIUnavailable
from tests.helpers import FakeRunner, fake_cli


def test_command_is_headless_tool_free_and_prompt_goes_to_stdin():
    runner = FakeRunner(text='hello')
    cli = fake_cli(runner)
    result = cli.complete('secret prompt text', system='be brief')

    call = runner.calls[-1]
    cmd = call['cmd']
    assert cmd[:2] == ['/bin/sh', '-p']
    assert cmd[cmd.index('--output-format') + 1] == 'json'
    assert cmd[cmd.index('--tools') + 1] == ''          # no tools for the model
    assert '--no-session-persistence' in cmd
    assert cmd[cmd.index('--system-prompt') + 1] == 'be brief'
    assert 'secret prompt text' not in ' '.join(cmd)     # prompt never in argv
    assert call['input'] == 'secret prompt text'
    assert result.text == 'hello'
    assert result.model == 'claude-sonnet-test'


def test_json_schema_returns_structured_output():
    runner = FakeRunner(structured={'answer': 'yes'})
    cli = fake_cli(runner)
    data = cli.complete_json('q', {'type': 'object', 'properties': {'answer': {'type': 'string'}}})
    assert data == {'answer': 'yes'}
    assert '--json-schema' in runner.calls[-1]['cmd']


def test_error_result_raises():
    cli = fake_cli(FakeRunner(is_error=True, text='boom'))
    with pytest.raises(ClaudeCLIError, match='boom'):
        cli.complete('q')


def test_timeout_raises_cli_error():
    cli = fake_cli(FakeRunner(raise_exc=subprocess.TimeoutExpired('claude', 1)), timeout=1)
    with pytest.raises(ClaudeCLIError, match='timed out'):
        cli.complete('q')


def test_missing_binary_is_unavailable(monkeypatch):
    monkeypatch.setattr('shutil.which', lambda name: None)
    cli = ClaudeCLI(ClaudeCLISettings(binary=None), runner=FakeRunner())
    assert cli.is_available() is False
    assert 'not found' in cli.status()['detail']
    with pytest.raises(ClaudeCLIUnavailable):
        cli.complete('q')


def test_disabled_by_config():
    cli = fake_cli(FakeRunner(), enabled=False)
    assert cli.is_available() is False
    with pytest.raises(ClaudeCLIUnavailable):
        cli.complete('q')


def test_cache_reuses_identical_prompt():
    runner = FakeRunner(text='cached?')
    cli = fake_cli(runner, cache_ttl=60)
    first = cli.complete('same')
    second = cli.complete('same')
    assert first.cached is False and second.cached is True
    assert len(runner.calls) == 1


def test_nested_session_env_vars_are_removed(monkeypatch):
    monkeypatch.setenv('CLAUDECODE', '1')
    monkeypatch.setenv('KEEP_ME', 'yes')
    runner = FakeRunner()
    fake_cli(runner).complete('q')
    env = runner.calls[-1]['env']
    assert 'CLAUDECODE' not in env and env['KEEP_ME'] == 'yes'


def test_status_reports_version_and_model():
    status = fake_cli(FakeRunner(), model='opus').status()
    assert status['available'] is True
    assert status['version'].startswith('9.9.9')
    assert status['model'] == 'opus'
