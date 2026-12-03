"""Screener page and API: reads saved runs, starts runs only for admins, serves charts safely."""
import json

import pytest

from app.api import screener_routes
from app.quant.screen import report

pytestmark = pytest.mark.api

RESULT = {
    'run_id': '20261203T0916', 'generated_at': '2026-12-03T09:16:00', 'as_of': '2026-12-02', 'index': 'smallcap250',
    'universe_count': 3, 'survivors_count': 2, 'also_kept_count': 0, 'charts': ['prices.png'],
    'top': [{'symbol': 'ABC', 'chart': {'close': [1, 2, 3]}, 'families': {}}], 'near_misses': [], 'removed': [],
}


@pytest.fixture()
def runs(tmp_path, monkeypatch):
    run = tmp_path / RESULT['run_id']
    (run / 'charts').mkdir(parents=True)
    (run / 'results.json').write_text(json.dumps(RESULT))
    (run / 'charts' / 'prices.png').write_bytes(b'\x89PNG\r\n\x1a\nfake')
    monkeypatch.setattr(report, 'RUNS_DIR', str(tmp_path))
    return tmp_path


def test_page_requires_login(client):
    assert client.get('/screener').status_code in (302, 401)
    assert client.get('/api/screener/latest').status_code in (302, 401)


def test_page_renders(logged_in_client):
    res = logged_in_client.get('/screener')
    assert res.status_code == 200 and 'Small-cap screener' in res.data.decode()


def test_latest_strips_chart_arrays(logged_in_client, runs):
    data = logged_in_client.get('/api/screener/latest').get_json()
    assert data['result']['run_id'] == RESULT['run_id']
    assert 'chart' not in data['result']['top'][0]


def test_latest_without_runs(logged_in_client, tmp_path, monkeypatch):
    monkeypatch.setattr(report, 'RUNS_DIR', str(tmp_path / 'none'))
    assert logged_in_client.get('/api/screener/latest').get_json() == {'success': True, 'result': None}


def test_run_is_admin_only_and_one_at_a_time(logged_in_client, monkeypatch):
    monkeypatch.setattr(screener_routes, '_is_admin', lambda: False)
    assert logged_in_client.post('/api/screener/run', json={}).status_code == 403
    monkeypatch.setattr(screener_routes, '_is_admin', lambda: True)
    started = []
    monkeypatch.setattr(screener_routes.threading, 'Thread',
                        lambda **kw: type('T', (), {'start': lambda self: started.append(kw['args'])})())
    try:
        assert logged_in_client.post('/api/screener/run', json={'position_inr': 200000}).status_code == 202
        assert started and started[0][1] == 200000
        assert logged_in_client.post('/api/screener/run', json={}).status_code == 409
        assert logged_in_client.post('/api/screener/run', json={'top': 'x'}).status_code in (400, 409)
    finally:
        screener_routes._state['running'] = False


def test_charts_are_served_only_from_run_folders(logged_in_client, runs):
    ok = logged_in_client.get(f"/screener/charts/{RESULT['run_id']}/prices.png")
    assert ok.status_code == 200 and ok.mimetype == 'image/png'
    assert logged_in_client.get('/screener/charts/..%2F..%2Fetc/passwd').status_code == 404
    assert logged_in_client.get(f"/screener/charts/{RESULT['run_id']}/report.md").status_code == 404
    assert logged_in_client.get('/screener/charts/20990101T0000/prices.png').status_code == 404
