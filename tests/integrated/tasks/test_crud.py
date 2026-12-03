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


def test_workspace_task_crud(client: TestClient) -> None:
    """When an owner creates, reads, lists, updates, and deletes a workspace task.
    Then each operation succeeds and the deleted task returns 404 Task not found."""
    register(client)
    headers = login(client)
    workspace = create_workspace(client, headers)
    workspace_id = workspace["id"]

    created = post_tasks(
        client,
        workspace_id,
        headers,
        [{"title": "First task", "description": "Test description"}],
    )

    assert created.status_code == 201, created.text
    body = created.json()
    assert isinstance(body, list) and len(body) == 1
    task = body[0]
    task_id = task["id"]
    assert UUID(task_id)
    assert task["title"] == "First task"
    assert task["status"] == "pending"
    assert task["workspace_id"] == workspace_id
    assert task["updated_at"] is None

    fetched = client.get(tasks_url(workspace_id, task_id), headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == task_id

    listed = client.get(tasks_url(workspace_id), headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    updated = client.patch(
        tasks_url(workspace_id, task_id),
        json={"title": "Updated task", "status": "completed"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated task"
    assert updated.json()["status"] == "completed"
    assert updated.json()["updated_at"] is not None
    assert (
        updated.json()["updated_at"].endswith("Z")
        or updated.json()["updated_at"].endswith("+00:00")
    )

    deleted = delete_tasks(client, workspace_id, headers, [task_id])
    assert deleted.status_code == 204
    assert deleted.content == b""

    missing = client.get(tasks_url(workspace_id, task_id), headers=headers)
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Task not found"

def test_missing_task_update_404_delete_ignores_unknown(
    client: TestClient,
) -> None:
    """When PATCH and bulk DELETE target an unknown task ID.
    Then PATCH returns 404 Task not found while DELETE returns 204."""
    register(client)
    headers = login(client)
    workspace = create_workspace(client, headers)
    workspace_id = workspace["id"]
    missing_task_id = str(uuid4())

    updated = client.patch(
        tasks_url(workspace_id, missing_task_id),
        json={"title": "Does not exist"},
        headers=headers,
    )
    deleted = delete_tasks(client, workspace_id, headers, [missing_task_id])

    assert updated.status_code == 404
    assert updated.json()["detail"] == "Task not found"
    assert deleted.status_code == 204

def test_protected_tasks_require_authentication(client: TestClient) -> None:
    """When GET /workspaces/{workspace_id}/tasks without authentication.
    Then 401 is returned."""
    response = client.get(tasks_url(str(uuid4())))

    assert response.status_code == 401

def test_reject_empty_workspace_name_and_task_title(client: TestClient) -> None:
    """When workspace create or task create/update receives an empty required name or title.
    Then each request returns 422."""
    register(client)
    headers = login(client)

    empty_workspace = client.post(
        "/workspaces",
        json={"name": ""},
        headers=headers,
    )
    assert empty_workspace.status_code == 422

    workspace = create_workspace(client, headers)
    workspace_id = workspace["id"]

    empty_create = post_tasks(
        client, workspace_id, headers, [{"title": ""}]
    )
    assert empty_create.status_code == 422

    created = post_tasks(
        client, workspace_id, headers, [{"title": "Valid"}]
    )
    assert created.status_code == 201, created.text
    task_id = created.json()[0]["id"]

    empty_update = client.patch(
        tasks_url(workspace_id, task_id),
        json={"title": ""},
        headers=headers,
    )
    assert empty_update.status_code == 422

def test_reject_oversized_email_and_task_description(client: TestClient) -> None:
    # Valid-looking shape but over the 254-char cap (and EmailStr length rules).
    """When registration exceeds the email limit or task create/update exceeds 5000 description characters.
    Then each oversized payload returns 422 while a 5000-character description succeeds."""
    oversized_email = f"{'a' * 64}@{'b' * 200}.com"
    assert len(oversized_email) > 254

    rejected_register = client.post(
        "/auth/register",
        json={"email": oversized_email, "password": PASSWORD},
    )
    assert rejected_register.status_code == 422

    register(client)
    headers = login(client)
    workspace = create_workspace(client, headers)
    workspace_id = workspace["id"]

    rejected_create = post_tasks(
        client,
        workspace_id,
        headers,
        [{"title": "Ok", "description": "x" * 5001}],
    )
    assert rejected_create.status_code == 422

    created = post_tasks(
        client,
        workspace_id,
        headers,
        [{"title": "Ok", "description": "x" * 5000}],
    )
    assert created.status_code == 201, created.text
    task_id = created.json()[0]["id"]

    rejected_update = client.patch(
        tasks_url(workspace_id, task_id),
        json={"description": "y" * 5001},
        headers=headers,
    )
    assert rejected_update.status_code == 422
