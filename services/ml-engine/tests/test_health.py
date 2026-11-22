from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

client = TestClient(app)


def test_health_endpoint_returns_structure() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == settings.app_name
    assert "database" in payload
    assert payload["status"] in {"ok", "degraded"}


def test_v1_health_requires_service_token() -> None:
    unauthorized = client.get("/v1/health")
    assert unauthorized.status_code == 401

    authorized = client.get(
        "/v1/health",
        headers={"X-Service-Token": settings.ml_service_token},
    )
    assert authorized.status_code == 200
