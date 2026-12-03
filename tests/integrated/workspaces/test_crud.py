from fastapi.testclient import TestClient

from tests.integrated.helpers import login, register


def test_list_workspaces_empty_when_none(client: TestClient) -> None:
    """When GET /workspaces for a user with no workspaces.
    Then 200 returns an empty list."""
    register(client)
    headers = login(client)

    response = client.get("/workspaces", headers=headers)
    assert response.status_code == 200
    assert response.json() == []
