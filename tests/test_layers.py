"""The calculation layer (app/quant) and the AI layer (app/ai) stay separate."""
import ast
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
QUANT = ROOT / 'app' / 'quant'
AI = ROOT / 'app' / 'ai'


def _imports(path):
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


def test_quant_never_imports_ai_or_runs_processes():
    for path in QUANT.rglob('*.py'):
        for mod in _imports(path):
            assert not mod.startswith(('app.ai', 'app.llm', 'subprocess')), f'{path.relative_to(ROOT)} imports {mod}'


def test_quant_does_not_pull_in_ai_even_indirectly():
    mods = sorted('.'.join(p.relative_to(ROOT).with_suffix('').parts) for p in QUANT.rglob('*.py'))
    code = ('import importlib, sys\n'
            f'for m in {[m.removesuffix(".__init__") for m in mods]!r}: importlib.import_module(m)\n'
            "print(sorted(m for m in sys.modules if m.startswith('app.ai')))")
    out = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip() == '[]', f'app.quant pulls in {out.stdout.strip()}'


def test_every_claude_call_is_grounding_checked():
    """Any AI module that calls Claude must also run the grounding check on what comes back."""
    for path in AI.glob('*.py'):
        src = path.read_text()
        if path.name in ('claude_cli.py', '__init__.py', 'grounding.py'):
            continue
        calls = '.complete(' in src or '.complete_json(' in src
        if calls:
            assert 'ungrounded_numbers' in src, f'{path.name} calls Claude without the grounding check'
