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


def test_task_assignee_must_be_workspace_member(client: TestClient) -> None:
    """When task create or update assigns members, outsiders, missing users, or null.
    Then members and null succeed while non-members return 400; missing tasks return 404."""
    owner = register(client, email="owner@example.com")
    owner_headers = login(client, email="owner@example.com")
    workspace = create_workspace(client, owner_headers)
    workspace_id = workspace["id"]

    outsider = register(client, email="outsider@example.com")
    member = register(client, email="member@example.com")

    added = client.post(
        f"/workspaces/{workspace_id}/members",
        json={"user_id": member["id"], "role": "editor"},
        headers=owner_headers,
    )
    assert added.status_code == 201, added.text

    missing_user = post_tasks(
        client,
        workspace_id,
        owner_headers,
        [{"title": "Bad user", "assigned_user_id": str(uuid4())}],
    )
    assert missing_user.status_code == 400
    assert missing_user.json()["detail"] == "Assignee is not a member of the workspace"

    non_member = post_tasks(
        client,
        workspace_id,
        owner_headers,
        [{"title": "Outsider", "assigned_user_id": outsider["id"]}],
    )
    assert non_member.status_code == 400
    assert non_member.json()["detail"] == "Assignee is not a member of the workspace"

    created = post_tasks(
        client,
        workspace_id,
        owner_headers,
        [{"title": "Assigned", "assigned_user_id": member["id"]}],
    )
    assert created.status_code == 201, created.text
    assert created.json()[0]["assigned_user_id"] == member["id"]
    task_id = created.json()[0]["id"]

    reassigned = client.patch(
        tasks_url(workspace_id, task_id),
        json={"assigned_user_id": owner["id"]},
        headers=owner_headers,
    )
    assert reassigned.status_code == 200
    assert reassigned.json()["assigned_user_id"] == owner["id"]

    cleared = client.patch(
        tasks_url(workspace_id, task_id),
        json={"assigned_user_id": None},
        headers=owner_headers,
    )
    assert cleared.status_code == 200
    assert cleared.json()["assigned_user_id"] is None

    # Existing task + non-member assignee -> assignee error
    bad_assignee = client.patch(
        tasks_url(workspace_id, task_id),
        json={"assigned_user_id": outsider["id"]},
        headers=owner_headers,
    )
    assert bad_assignee.status_code == 400
    assert bad_assignee.json()["detail"] == "Assignee is not a member of the workspace"

    # Missing task + non-member assignee -> not-found (exist check before assignee)
    missing_with_assignee = client.patch(
        tasks_url(workspace_id, str(uuid4())),
        json={"assigned_user_id": outsider["id"]},
        headers=owner_headers,
    )
    assert missing_with_assignee.status_code == 404
    assert missing_with_assignee.json()["detail"] == "Task not found"
