"""
Claude CLI client — the single LLM backend for StockSense.

Every LLM request in the app goes through the locally installed ``claude``
command (Claude Code) in headless mode::

    claude -p --output-format json --tools "" ... < prompt

Why the CLI instead of an HTTP SDK:
  * it reuses the login you already have on this machine (no API keys in .env)
  * it runs locally next to the app, like Ollama did, but with a far stronger model

Safety choices:
  * ``--tools ""`` — the model gets no tools, so text from users or web data
    inside a prompt cannot make it run commands or read files.
  * the prompt goes in on stdin (never in argv), so it is not visible in ``ps``
    and has no shell-quoting or length problems.
  * runs from an empty scratch directory so no project CLAUDE.md or settings
    leak into the conversation.
  * a semaphore caps how many CLI processes run at once.

Configuration (environment variables, all optional):
  CLAUDE_CLI_PATH          path to the ``claude`` binary (default: found on PATH)
  CLAUDE_MODEL             model alias or full id (default: ``sonnet``)
  CLAUDE_TIMEOUT           seconds per call (default: 120)
  CLAUDE_MAX_CONCURRENCY   parallel CLI processes (default: 2)
  CLAUDE_CACHE_TTL         seconds to cache identical prompts (default: 900, 0 = off)
  CLAUDE_MAX_BUDGET_USD    optional per-call spend cap passed to ``--max-budget-usd``
  CLAUDE_CLI_ENABLED       set to ``false`` to turn every LLM feature off
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess  # nosec B404 - we run a fixed, trusted binary without a shell
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

# Environment variables that make a child ``claude`` think it is nested inside
# another Claude Code session. Removed so the app works when launched from one.
_NESTING_ENV_VARS = ('CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'CLAUDE_CODE_SSE_PORT')


class ClaudeCLIError(RuntimeError):
    """The CLI ran but the call failed (timeout, error result, bad output)."""


class ClaudeCLIUnavailable(ClaudeCLIError):
    """The CLI is not installed, not on PATH, or disabled by configuration."""


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


@dataclass
class ClaudeCLISettings:
    binary: Optional[str] = None
    model: str = 'sonnet'
    timeout: float = 120.0
    max_concurrency: int = 2
    cache_ttl: float = 900.0
    max_budget_usd: Optional[float] = None
    enabled: bool = True

    @classmethod
    def from_env(cls) -> 'ClaudeCLISettings':
        budget = os.getenv('CLAUDE_MAX_BUDGET_USD')
        return cls(
            binary=os.getenv('CLAUDE_CLI_PATH') or None,
            model=os.getenv('CLAUDE_MODEL', 'sonnet') or 'sonnet',
            timeout=_env_float('CLAUDE_TIMEOUT', 120.0),
            max_concurrency=max(1, int(_env_float('CLAUDE_MAX_CONCURRENCY', 2))),
            cache_ttl=max(0.0, _env_float('CLAUDE_CACHE_TTL', 900.0)),
            max_budget_usd=float(budget) if budget else None,
            enabled=os.getenv('CLAUDE_CLI_ENABLED', 'true').strip().lower() not in ('0', 'false', 'no', 'off'),
        )


@dataclass
class LLMResult:
    text: str
    data: Optional[Any] = None  # parsed structured output when a JSON schema was given
    model: str = ''
    cost_usd: float = 0.0
    duration_ms: int = 0
    cached: bool = False
    raw: Dict[str, Any] = field(default_factory=dict)


Runner = Callable[..., subprocess.CompletedProcess]


class ClaudeCLI:
    """Thin, thread-safe wrapper around ``claude -p``."""

    def __init__(self, settings: Optional[ClaudeCLISettings] = None, runner: Optional[Runner] = None):
        self.settings = settings or ClaudeCLISettings.from_env()
        self._runner: Runner = runner or subprocess.run
        self._semaphore = threading.BoundedSemaphore(self.settings.max_concurrency)
        self._cache: Dict[str, tuple] = {}
        self._cache_lock = threading.Lock()
        self._version: Optional[str] = None
        self._version_checked_at = 0.0
        self._workdir: Optional[str] = None

    # ------------------------------------------------------------------ #
    #  Availability
    # ------------------------------------------------------------------ #
    def binary_path(self) -> Optional[str]:
        if self.settings.binary:
            return self.settings.binary if os.path.exists(self.settings.binary) else shutil.which(self.settings.binary)
        return shutil.which('claude')

    def version(self, refresh: bool = False) -> Optional[str]:
        """Return the CLI version string, or None when unavailable (cached 5 minutes)."""
        if not self.settings.enabled:
            return None
        if not refresh and self._version_checked_at and time.time() - self._version_checked_at < 300:
            return self._version
        self._version_checked_at = time.time()
        self._version = None
        binary = self.binary_path()
        if not binary:
            return None
        try:
            proc = self._runner(
                [binary, '--version'], capture_output=True, text=True, timeout=20, env=self._child_env(),
            )
            if proc.returncode == 0:
                self._version = (proc.stdout or '').strip() or 'unknown'
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning('claude --version failed: %s', exc)
        return self._version

    def is_available(self) -> bool:
        return self.version() is not None

    def status(self) -> Dict[str, Any]:
        version = self.version()
        if not self.settings.enabled:
            detail = 'Disabled (CLAUDE_CLI_ENABLED=false)'
        elif not self.binary_path():
            detail = 'claude CLI not found on PATH — install Claude Code and run `claude` once to log in'
        elif version is None:
            detail = 'claude CLI found but did not respond to --version'
        else:
            detail = f'Ready — {version}, model={self.settings.model}'
        return {
            'provider': 'claude_cli',
            'available': version is not None,
            'enabled': self.settings.enabled,
            'binary': self.binary_path(),
            'version': version,
            'model': self.settings.model,
            'detail': detail,
        }

    # ------------------------------------------------------------------ #
    #  Calls
    # ------------------------------------------------------------------ #
    def complete(
        self,
        prompt: str,
        system: Optional[str] = None,
        schema: Optional[Dict[str, Any]] = None,
        model: Optional[str] = None,
        timeout: Optional[float] = None,
        use_cache: bool = True,
    ) -> LLMResult:
        """Send one prompt and return the reply.

        With ``schema`` the CLI validates the reply against that JSON Schema and
        the parsed object is in ``LLMResult.data``.
        """
        if not self.settings.enabled:
            raise ClaudeCLIUnavailable('Claude CLI is disabled (CLAUDE_CLI_ENABLED=false)')
        binary = self.binary_path()
        if not binary:
            raise ClaudeCLIUnavailable('claude CLI not found on PATH')

        model = model or self.settings.model
        key = self._cache_key(prompt, system, schema, model)
        if use_cache and self.settings.cache_ttl > 0:
            hit = self._cache_get(key)
            if hit is not None:
                return hit

        cmd = self._build_command(binary, system, schema, model)
        timeout = timeout or self.settings.timeout
        started = time.time()
        with self._semaphore:
            try:
                proc = self._runner(
                    cmd,
                    input=prompt,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    env=self._child_env(),
                    cwd=self._scratch_dir(),
                )
            except subprocess.TimeoutExpired as exc:
                raise ClaudeCLIError(f'claude CLI timed out after {timeout:.0f}s') from exc
            except OSError as exc:
                raise ClaudeCLIUnavailable(f'could not start claude CLI: {exc}') from exc

        result = self._parse_output(proc, schema is not None, model)
        result.duration_ms = result.duration_ms or int((time.time() - started) * 1000)
        if use_cache and self.settings.cache_ttl > 0:
            self._cache_put(key, result)
        return result

    def complete_json(self, prompt: str, schema: Dict[str, Any], system: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        """Like :meth:`complete` but returns the validated JSON object."""
        result = self.complete(prompt, system=system, schema=schema, **kwargs)
        if not isinstance(result.data, dict):
            raise ClaudeCLIError('claude CLI returned no structured output')
        return result.data

    # ------------------------------------------------------------------ #
    #  Internals
    # ------------------------------------------------------------------ #
    def _build_command(self, binary: str, system: Optional[str], schema: Optional[Dict], model: str) -> List[str]:
        cmd = [
            binary, '-p',
            '--output-format', 'json',
            '--tools', '',
            '--no-session-persistence',
            '--strict-mcp-config',
            '--disable-slash-commands',
            '--model', model,
        ]
        if system:
            cmd += ['--system-prompt', system]
        if schema:
            cmd += ['--json-schema', json.dumps(schema, separators=(',', ':'))]
        if self.settings.max_budget_usd:
            cmd += ['--max-budget-usd', str(self.settings.max_budget_usd)]
        return cmd

    @staticmethod
    def _child_env() -> Dict[str, str]:
        env = dict(os.environ)
        for name in _NESTING_ENV_VARS:
            env.pop(name, None)
        return env

    def _scratch_dir(self) -> str:
        if not self._workdir or not os.path.isdir(self._workdir):
            self._workdir = tempfile.mkdtemp(prefix='stocksense-claude-')
        return self._workdir

    @staticmethod
    def _parse_output(proc: subprocess.CompletedProcess, want_json: bool, model: str) -> LLMResult:
        stdout = (proc.stdout or '').strip()
        if not stdout:
            err = (proc.stderr or '').strip()[:300]
            raise ClaudeCLIError(f'claude CLI exited with code {proc.returncode} and no output: {err}')
        try:
            payload = json.loads(stdout.splitlines()[-1] if not stdout.startswith('{') else stdout)
        except json.JSONDecodeError as exc:
            raise ClaudeCLIError(f'claude CLI returned non-JSON output: {stdout[:200]}') from exc

        if payload.get('is_error') or payload.get('subtype') not in (None, 'success'):
            detail = payload.get('result') or payload.get('subtype') or 'unknown error'
            raise ClaudeCLIError(f'claude CLI reported an error: {str(detail)[:300]}')

        text = payload.get('result') or ''
        data = None
        if want_json:
            data = payload.get('structured_output')
            if data is None and text:
                try:
                    data = json.loads(text)
                except json.JSONDecodeError:
                    data = None
        used_model = next(iter(payload.get('modelUsage') or {}), model)
        return LLMResult(
            text=text,
            data=data,
            model=used_model,
            cost_usd=float(payload.get('total_cost_usd') or 0.0),
            duration_ms=int(payload.get('duration_ms') or 0),
            raw=payload,
        )

    @staticmethod
    def _cache_key(prompt: str, system: Optional[str], schema: Optional[Dict], model: str) -> str:
        blob = json.dumps([prompt, system, schema, model], sort_keys=True, default=str)
        return hashlib.sha256(blob.encode('utf-8')).hexdigest()

    def _cache_get(self, key: str) -> Optional[LLMResult]:
        with self._cache_lock:
            entry = self._cache.get(key)
            if not entry:
                return None
            expires, result = entry
            if expires < time.time():
                self._cache.pop(key, None)
                return None
        return LLMResult(**{**result.__dict__, 'cached': True})

    def _cache_put(self, key: str, result: LLMResult) -> None:
        with self._cache_lock:
            if len(self._cache) > 256:  # keep memory bounded
                oldest = sorted(self._cache.items(), key=lambda kv: kv[1][0])[:64]
                for k, _ in oldest:
                    self._cache.pop(k, None)
            self._cache[key] = (time.time() + self.settings.cache_ttl, result)


_client: Optional[ClaudeCLI] = None
_client_lock = threading.Lock()


def get_claude_cli() -> ClaudeCLI:
    """Process-wide shared client."""
    global _client
    with _client_lock:
        if _client is None:
            _client = ClaudeCLI()
        return _client


def set_claude_cli(client: Optional[ClaudeCLI]) -> None:
    """Swap the shared client (used by tests)."""
    global _client
    with _client_lock:
        _client = client
