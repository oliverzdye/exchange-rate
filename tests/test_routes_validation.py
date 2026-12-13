import pytest
from fastapi.testclient import TestClient

from app.main import app, services


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(services, "start_scheduler", lambda: None)
    monkeypatch.setattr(services, "start_news_scheduler", lambda: None)
    with TestClient(app) as test_client:
        yield test_client


def test_forecast_rejects_unknown_market(client):
    response = client.get("/api/forecast?market=JPY")

    assert response.status_code == 400


def test_history_rejects_non_positive_days(client):
    response = client.get("/api/history?days=0")

    assert response.status_code == 422


def test_alert_creation_rejects_zero_threshold(client):
    response = client.post("/api/alerts?threshold=0")

    assert response.status_code == 422


def test_report_rejects_unknown_market(client):
    response = client.get("/api/report?market=JPY")

    assert response.status_code == 400


def test_overview_exposes_data_status(client, monkeypatch):
    monkeypatch.setattr(services, "ensure_ready", lambda: None)
    monkeypatch.setattr(services, "get_latest_rates", lambda: {"CNY": 7.1, "CNH": 7.11})
    monkeypatch.setattr(services, "get_sources", lambda: {"CNY": "live", "CNH": "cny-derived"})
    monkeypatch.setattr(services, "get_health", lambda: {})
    monkeypatch.setattr(services, "refresh_status", lambda: {"latest_data_date": "2026-11-20"})
    monkeypatch.setattr(services, "check_alerts_now", lambda: [])
    monkeypatch.setattr(services, "get_forecasts", lambda market: {})

    response = client.get("/api/overview")

    assert response.status_code == 200
    assert response.json()["data_status"]["latest_data_date"] == "2026-11-20"
