from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from tests.integrated.helpers import (
    FORBIDDEN_DETAIL,
    PASSWORD,
    create_workspace,
    delete_tasks,
    login,
    post_tasks,
    register,
    tasks_url,
)


def test_viewer_cannot_create_or_delete_task(client: TestClient) -> None:
    """When a workspace viewer lists, creates, and deletes tasks.
    Then listing returns 200 while create and delete return 403."""
    register(client, email="owner@example.com")
    owner_headers = login(client, email="owner@example.com")
    workspace = create_workspace(client, owner_headers)
    workspace_id = workspace["id"]

    viewer = register(client, email="viewer@example.com")
    viewer_headers = login(client, email="viewer@example.com")

    added = client.post(
        f"/workspaces/{workspace_id}/members",
        json={"user_id": viewer["id"], "role": "viewer"},
        headers=owner_headers,
    )
    assert added.status_code == 201, added.text

    create_as_viewer = post_tasks(
        client, workspace_id, viewer_headers, [{"title": "Nope"}]
    )
    assert create_as_viewer.status_code == 403

    created = post_tasks(
        client, workspace_id, owner_headers, [{"title": "Owner task"}]
    )
    assert created.status_code == 201, created.text
    task_id = created.json()[0]["id"]

    listed = client.get(tasks_url(workspace_id), headers=viewer_headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    delete_as_viewer = delete_tasks(
        client, workspace_id, viewer_headers, [task_id]
    )
    assert delete_as_viewer.status_code == 403
