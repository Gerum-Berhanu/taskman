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


def test_list_create_multi_and_rejects_empty_or_bare_object(
    client: TestClient,
) -> None:
    """When POST /workspaces/{workspace_id}/tasks receives a batch, an empty list, or a bare object.
    Then a valid batch returns 201 while empty and non-list bodies return 422."""
    register(client)
    headers = login(client)
    workspace_id = create_workspace(client, headers)["id"]

    multi = post_tasks(
        client,
        workspace_id,
        headers,
        [{"title": "A"}, {"title": "B"}],
    )
    assert multi.status_code == 201, multi.text
    assert len(multi.json()) == 2
    assert [t["title"] for t in multi.json()] == ["A", "B"]

    empty = post_tasks(client, workspace_id, headers, [])
    assert empty.status_code == 422
    assert isinstance(empty.json()["detail"], list)

    bare = client.post(
        tasks_url(workspace_id),
        json={"title": "Bare"},
        headers=headers,
    )
    assert bare.status_code == 422
    assert isinstance(bare.json()["detail"], list)

def test_list_create_over_max_rejected(client: TestClient) -> None:
    """When POST /workspaces/{workspace_id}/tasks receives 51 items.
    Then 422 rejects the batch above the 50-item maximum."""
    register(client)
    headers = login(client)
    workspace_id = create_workspace(client, headers)["id"]

    # TaskCreateBatch max_length uses settings.task_bulk_max_items (default 50).
    over = post_tasks(
        client,
        workspace_id,
        headers,
        [{"title": f"T{i}"} for i in range(51)],
    )
    assert over.status_code == 422

def test_list_create_bad_assignee_creates_none(client: TestClient) -> None:
    """When a task batch contains one valid assignee and one non-member assignee.
    Then 400 rejects the batch and no tasks are created."""
    register(client, email="owner@example.com")
    headers = login(client, email="owner@example.com")
    workspace_id = create_workspace(client, headers)["id"]
    member = register(client, email="member@example.com")
    added = client.post(
        f"/workspaces/{workspace_id}/members",
        json={"user_id": member["id"], "role": "editor"},
        headers=headers,
    )
    assert added.status_code == 201, added.text

    before = client.get(tasks_url(workspace_id), headers=headers)
    assert before.status_code == 200
    assert before.json() == []

    rejected = post_tasks(
        client,
        workspace_id,
        headers,
        [
            {"title": "Ok", "assigned_user_id": member["id"]},
            {"title": "Bad", "assigned_user_id": str(uuid4())},
        ],
    )
    assert rejected.status_code == 400
    assert rejected.json()["detail"] == "Assignee is not a member of the workspace"

    after = client.get(tasks_url(workspace_id), headers=headers)
    assert after.status_code == 200
    assert after.json() == []

def test_list_delete_multi_and_ignores_unknown_ids(client: TestClient) -> None:
    """When bulk DELETE receives known and unknown task IDs.
    Then 204 deletes known tasks and safely ignores unknown IDs."""
    register(client)
    headers = login(client)
    workspace_id = create_workspace(client, headers)["id"]

    created = post_tasks(
        client,
        workspace_id,
        headers,
        [{"title": "Keep-or-kill-1"}, {"title": "Keep-or-kill-2"}],
    )
    assert created.status_code == 201, created.text
    ids = [t["id"] for t in created.json()]

    deleted = delete_tasks(
        client, workspace_id, headers, [ids[0], str(uuid4()), ids[1]]
    )
    assert deleted.status_code == 204

    listed = client.get(tasks_url(workspace_id), headers=headers)
    assert listed.status_code == 200
    assert listed.json() == []

    again = delete_tasks(client, workspace_id, headers, [str(uuid4())])
    assert again.status_code == 204

def test_list_delete_empty_rejected_editor_forbidden(client: TestClient) -> None:
    """When bulk DELETE receives an empty list or is called by an editor.
    Then the empty request returns 422 and the editor request returns 403."""
    register(client, email="owner@example.com")
    owner_headers = login(client, email="owner@example.com")
    workspace_id = create_workspace(client, owner_headers)["id"]

    editor = register(client, email="editor@example.com")
    editor_headers = login(client, email="editor@example.com")
    added = client.post(
        f"/workspaces/{workspace_id}/members",
        json={"user_id": editor["id"], "role": "editor"},
        headers=owner_headers,
    )
    assert added.status_code == 201, added.text

    created = post_tasks(
        client, workspace_id, owner_headers, [{"title": "Owned"}]
    )
    assert created.status_code == 201, created.text
    task_id = created.json()[0]["id"]

    empty = delete_tasks(client, workspace_id, owner_headers, [])
    assert empty.status_code == 422

    as_editor = delete_tasks(client, workspace_id, editor_headers, [task_id])
    assert as_editor.status_code == 403

    old_path = client.delete(tasks_url(workspace_id, task_id), headers=owner_headers)
    assert old_path.status_code in (404, 405)
