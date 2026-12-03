import pytest

pytestmark = pytest.mark.api


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


def test_market_indices_logged_in(logged_in_client):
    response = logged_in_client.get("/api/dashboard/market-indices")
    assert response.status_code == 200

    payload = response.get_json()
    assert payload["success"] is True
    assert len(payload["indices"]) >= 1


def test_system_background_status_needs_login(client):
    assert client.get("/api/system/background-status").status_code in (302, 401)


def test_system_background_status_for_admin(logged_in_client):
    response = logged_in_client.get("/api/system/background-status")
    assert response.status_code == 200
    assert "running" in response.get_json()
