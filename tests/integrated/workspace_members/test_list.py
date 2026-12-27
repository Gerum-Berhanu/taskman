from uuid import uuid4

from fastapi.testclient import TestClient

from tests.integrated.helpers import (
    FORBIDDEN_DETAIL,
    create_workspace,
    login,
    register,
)


def _members_url(workspace_id: str) -> str:
    return f"/workspaces/{workspace_id}/members"


def test_list_members_info(client: TestClient) -> None:
    """When an owner and a viewer list the members of their workspace.
    Then both get 200 with every member's id, email, and role in join order."""
    owner = register(client, email="owner@example.com")
    owner_headers = login(client, email="owner@example.com")
    workspace_id = create_workspace(client, owner_headers)["id"]

    viewer = register(client, email="viewer@example.com")
    viewer_headers = login(client, email="viewer@example.com")
    added = client.post(
        _members_url(workspace_id),
        json={"user_id": viewer["id"], "role": "viewer"},
        headers=owner_headers,
    )
    assert added.status_code == 201, added.text

    as_owner = client.get(_members_url(workspace_id), headers=owner_headers)
    as_viewer = client.get(_members_url(workspace_id), headers=viewer_headers)

    assert as_owner.status_code == 200, as_owner.text
    assert as_viewer.status_code == 200, as_viewer.text
    assert as_owner.json() == as_viewer.json()
    assert all(member["joined_at"] for member in as_owner.json())
    assert [(m["user_id"], m["email"], m["role"]) for m in as_owner.json()] == [
        (owner["id"], "owner@example.com", "owner"),
        (viewer["id"], "viewer@example.com", "viewer"),
    ]


def test_list_members_forbidden_for_non_member(client: TestClient) -> None:
    """When a stranger lists the members of a real or missing workspace.
    Then both return the same 403 Insufficient workspace permissions response."""
    register(client, email="owner@example.com")
    owner_headers = login(client, email="owner@example.com")
    workspace_id = create_workspace(client, owner_headers)["id"]

    register(client, email="stranger@example.com")
    stranger_headers = login(client, email="stranger@example.com")

    on_real = client.get(_members_url(workspace_id), headers=stranger_headers)
    on_missing = client.get(_members_url(str(uuid4())), headers=stranger_headers)

    assert on_real.status_code == 403
    assert on_missing.status_code == 403
    assert on_real.json() == on_missing.json()
    assert on_real.json()["detail"] == FORBIDDEN_DETAIL
