from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    """When GET /health.
    Then 200 and body {status: ok}."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
