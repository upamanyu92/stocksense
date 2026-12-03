"""
Small-cap screener page and API.

    GET  /screener                         page
    GET  /api/screener/latest              latest saved run (without the chart arrays)
    GET  /api/screener/status              whether a run is in progress and its last step
    POST /api/screener/run                 start a run in the background (admins only, one at a time)
    GET  /screener/charts/<run>/<file>     PNG charts of a saved run

The screen itself is calculation only (``app/quant/screen``); a run takes a couple of minutes, so it never runs
inside a request.
"""
from __future__ import annotations

import logging
import os
import re
import threading
from datetime import datetime
from typing import Any, Dict

from flask import Blueprint, abort, jsonify, render_template, request, send_from_directory
from flask_login import current_user, login_required

from app.quant.screen import report

logger = logging.getLogger(__name__)

screener_bp = Blueprint('screener', __name__)

_state: Dict[str, Any] = {'running': False, 'step': None, 'started_at': None, 'error': None, 'last_run': None}
_lock = threading.Lock()
RUN_ID = re.compile(r'^\d{8}T\d{4}$')
CHART_FILES = ('family_scores.png', 'prices.png', 'delivery.png', 'industries.png', 'market_cap.png', 'backtest.png')


def _is_admin() -> bool:
    try:
        from app.db.services.user_service import UserService
        user = UserService.get_by_id(current_user.id)
        return bool(user and user.is_admin)
    except Exception:
        return False


def _summary(result: Dict[str, Any]) -> Dict[str, Any]:
    """The saved run without the per-stock chart arrays, which only the PNGs need."""
    out = dict(result)
    out['top'] = [{k: v for k, v in r.items() if k != 'chart'} for r in result.get('top', [])]
    return out


def _run(top_n: int, position: float, runs_dir: str) -> None:
    from app.quant.screen.filters import Thresholds
    from app.quant.screen.run import run_screen

    def progress(step):
        with _lock:
            _state['step'] = step
    try:
        result = run_screen(top_n=top_n, thresholds=Thresholds(position_inr=position), progress=progress)
        folder = report.write(result, runs_dir=runs_dir)
        with _lock:
            _state.update(last_run=os.path.basename(folder), error=None)
    except Exception as exc:
        logger.error('screen run failed: %s', exc, exc_info=True)
        with _lock:
            _state['error'] = 'The screen could not finish. Check the server log for details.'
    finally:
        with _lock:
            _state.update(running=False, step=None)


@screener_bp.route('/screener')
@login_required
def screener_page():
    return render_template('screener.html', can_run=_is_admin())


@screener_bp.route('/api/screener/latest', methods=['GET'])
@login_required
def latest():
    result = report.latest()
    if result is None:
        return jsonify({'success': True, 'result': None})
    return jsonify({'success': True, 'result': _summary(result)})


@screener_bp.route('/api/screener/status', methods=['GET'])
@login_required
def status():
    with _lock:
        return jsonify({'success': True, **_state})


@screener_bp.route('/api/screener/run', methods=['POST'])
@login_required
def start_run():
    if not _is_admin():
        return jsonify({'success': False, 'error': 'Only an admin can start a screen run.'}), 403
    body = request.get_json(silent=True) or {}
    try:
        top_n = max(5, min(50, int(body.get('top', 20))))
        position = max(10_000.0, min(1e8, float(body.get('position_inr', 500_000))))
    except (TypeError, ValueError):
        return jsonify({'success': False, 'error': 'top and position_inr must be numbers.'}), 400
    with _lock:
        if _state['running']:
            return jsonify({'success': False, 'error': 'A screen is already running.'}), 409
        _state.update(running=True, step='Starting', error=None, started_at=datetime.now().isoformat(timespec='seconds'))
    threading.Thread(target=_run, args=(top_n, position, report.RUNS_DIR), daemon=True, name='screen-run').start()
    return jsonify({'success': True, 'started': True}), 202


@screener_bp.route('/screener/charts/<run_id>/<name>')
@login_required
def chart(run_id: str, name: str):
    # The path is built only from names the server owns: a run folder found by listing RUNS_DIR and a file name
    # from CHART_FILES. The request's values are compared against them, never joined into a path.
    file_name = next((f for f in CHART_FILES if f == name), None)
    runs_dir = report.RUNS_DIR
    try:
        runs = os.listdir(runs_dir)
    except OSError:
        runs = []
    run = next((r for r in runs if r == run_id and RUN_ID.match(r)), None)
    if file_name is None or run is None:
        abort(404)
    folder = os.path.join(runs_dir, run, 'charts')
    if not os.path.isfile(os.path.join(folder, file_name)):
        abort(404)
    return send_from_directory(folder, file_name, mimetype='image/png', max_age=3600)
