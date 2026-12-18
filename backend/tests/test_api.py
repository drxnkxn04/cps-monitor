import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        autostart=False,
        retention_days=0,
    )
    with TestClient(app) as test_client:
        yield test_client


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_sensors_are_seeded(client):
    response = client.get("/api/sensors")
    assert response.status_code == 200
    sensors = response.json()
    assert {sensor["id"] for sensor in sensors} == {
        "temp-01",
        "pressure-01",
        "vibration-01",
    }
    assert all(sensor["latest_status"] == "no_data" for sensor in sensors)


def test_normal_reading_is_stored(client):
    response = client.post("/api/sensors/temp-01/readings", json={"value": 22.5})
    assert response.status_code == 200
    assert response.json()["status"] == "normal"

    history = client.get("/api/sensors/temp-01/readings").json()
    assert len(history) == 1
    assert history[0]["value"] == 22.5


def test_threshold_breach_creates_alert(client):
    response = client.post("/api/sensors/temp-01/readings", json={"value": 35})
    assert response.status_code == 200
    assert response.json()["status"] == "alert"

    alerts = client.get("/api/alerts", params={"active_only": True}).json()
    assert len(alerts) == 1
    assert alerts[0]["sensor_id"] == "temp-01"
    assert alerts[0]["resolved"] is False


def test_normal_reading_resolves_active_alert(client):
    client.post("/api/sensors/pressure-01/readings", json={"value": 1.8})
    client.post("/api/sensors/pressure-01/readings", json={"value": 1.0})

    alerts = client.get("/api/alerts").json()
    assert len(alerts) == 1
    assert alerts[0]["resolved"] is True


def test_unknown_sensor_returns_404(client):
    response = client.post("/api/sensors/unknown/readings", json={"value": 1})
    assert response.status_code == 404


def test_history_limit(client):
    for value in (20, 21, 22):
        client.post("/api/sensors/temp-01/readings", json={"value": value})

    response = client.get("/api/sensors/temp-01/readings", params={"limit": 2})
    assert response.status_code == 200
    assert len(response.json()) == 2


def test_update_thresholds_applies_to_new_readings(client):
    response = client.patch(
        "/api/sensors/temp-01/thresholds",
        json={"min_threshold": 20, "max_threshold": 24},
    )
    assert response.status_code == 200
    assert response.json()["min_threshold"] == 20
    assert response.json()["max_threshold"] == 24

    reading = client.post("/api/sensors/temp-01/readings", json={"value": 26})
    assert reading.status_code == 200
    assert reading.json()["status"] == "alert"


@pytest.mark.parametrize("min_value,max_value", [(30, 20), (20, 20)])
def test_invalid_threshold_range_is_rejected(client, min_value, max_value):
    response = client.patch(
        "/api/sensors/temp-01/thresholds",
        json={"min_threshold": min_value, "max_threshold": max_value},
    )
    assert response.status_code == 422

    sensor = next(
        item for item in client.get("/api/sensors").json() if item["id"] == "temp-01"
    )
    assert sensor["min_threshold"] == 18
    assert sensor["max_threshold"] == 28


def test_update_thresholds_for_unknown_sensor_returns_404(client):
    response = client.patch(
        "/api/sensors/unknown/thresholds",
        json={"min_threshold": 1, "max_threshold": 2},
    )
    assert response.status_code == 404
