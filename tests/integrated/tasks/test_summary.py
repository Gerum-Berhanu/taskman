"""Task summary endpoint and Redis cache fail-open / hit behavior."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.integrated.helpers import (
    FORBIDDEN_DETAIL,
    create_workspace,
    delete_tasks,
    login,
    post_tasks,
    register,
    tasks_url,
)


def summary_url(workspace_id: str) -> str:
    return f"/workspaces/{workspace_id}/tasks/summary"


def test_summary_empty_workspace(client: TestClient) -> None:
    """When GET /workspaces/{workspace_id}/tasks/summary reads an empty workspace.
    Then 200 returns zero total, pending, in-progress, and completed counts."""
    register(client)
    headers = login(client)
    workspace = create_workspace(client, headers)

    response = client.get(summary_url(workspace["id"]), headers=headers)

    assert response.status_code == 200
    assert response.json() == {
        "workspace_id": workspace["id"],
        "total": 0,
        "pending": 0,
        "in_progress": 0,
        "completed": 0,
    }


def test_summary_counts_mixed_statuses(client: TestClient) -> None:
    """When GET /workspaces/{workspace_id}/tasks/summary reads mixed task statuses.
    Then 200 returns total 4 with two pending, one in-progress, and one completed."""
    register(client)
    headers = login(client)
    workspace_id = create_workspace(client, headers)["id"]

    pending = post_tasks(
        client, workspace_id, headers, [{"title": "Pending one"}]
    )
    assert pending.status_code == 201, pending.text

    pending_two = post_tasks(
        client, workspace_id, headers, [{"title": "Pending two"}]
    )
    assert pending_two.status_code == 201, pending_two.text

    in_progress = post_tasks(
        client, workspace_id, headers, [{"title": "In progress"}]
    )
    assert in_progress.status_code == 201, in_progress.text
    patched = client.patch(
        tasks_url(workspace_id, in_progress.json()[0]["id"]),
        json={"status": "in_progress"},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text

    completed = post_tasks(
        client, workspace_id, headers, [{"title": "Done"}]
    )
    assert completed.status_code == 201, completed.text
    done = client.patch(
        tasks_url(workspace_id, completed.json()[0]["id"]),
        json={"status": "completed"},
        headers=headers,
    )
    assert done.status_code == 200, done.text

    response = client.get(summary_url(workspace_id), headers=headers)

    assert response.status_code == 200
    assert response.json() == {
        "workspace_id": workspace_id,
        "total": 4,
        "pending": 2,
        "in_progress": 1,
        "completed": 1,
    }


def test_summary_viewer_can_read_stranger_forbidden(client: TestClient) -> None:
    """When a viewer and a stranger request a workspace task summary.
    Then the viewer gets 200 while real and missing workspaces return the stranger the same 403."""
    register(client, email="owner@example.com")
    owner_headers = login(client, email="owner@example.com")
    workspace_id = create_workspace(client, owner_headers)["id"]

    viewer = register(client, email="viewer@example.com")
    viewer_headers = login(client, email="viewer@example.com")
    added = client.post(
        f"/workspaces/{workspace_id}/members",
        json={"user_id": viewer["id"], "role": "viewer"},
        headers=owner_headers,
    )
    assert added.status_code == 201, added.text

    register(client, email="stranger@example.com")
    stranger_headers = login(client, email="stranger@example.com")

    as_viewer = client.get(summary_url(workspace_id), headers=viewer_headers)
    as_stranger = client.get(summary_url(workspace_id), headers=stranger_headers)
    as_stranger_missing = client.get(
        summary_url(str(uuid4())), headers=stranger_headers
    )

    assert as_viewer.status_code == 200
    assert as_stranger.status_code == 403
    assert as_stranger_missing.status_code == 403
    assert as_stranger.json()["detail"] == FORBIDDEN_DETAIL
    assert as_stranger.json() == as_stranger_missing.json()


def test_summary_tracks_create_update_delete(client: TestClient) -> None:
    """When tasks are created, completed, and deleted between summary requests.
    Then GET summary reflects each mutation's updated totals and status counts."""
    register(client)
    headers = login(client)
    workspace_id = create_workspace(client, headers)["id"]

    empty = client.get(summary_url(workspace_id), headers=headers)
    assert empty.status_code == 200
    assert empty.json()["total"] == 0

    created = post_tasks(
        client, workspace_id, headers, [{"title": "Track me"}]
    )
    assert created.status_code == 201, created.text
    task_id = created.json()[0]["id"]

    after_create = client.get(summary_url(workspace_id), headers=headers)
    assert after_create.status_code == 200
    assert after_create.json() == {
        "workspace_id": workspace_id,
        "total": 1,
        "pending": 1,
        "in_progress": 0,
        "completed": 0,
    }

    updated = client.patch(
        tasks_url(workspace_id, task_id),
        json={"status": "completed"},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text

    after_update = client.get(summary_url(workspace_id), headers=headers)
    assert after_update.status_code == 200
    assert after_update.json()["completed"] == 1
    assert after_update.json()["pending"] == 0
    assert after_update.json()["total"] == 1

    deleted = delete_tasks(client, workspace_id, headers, [task_id])
    assert deleted.status_code == 204

    after_delete = client.get(summary_url(workspace_id), headers=headers)
    assert after_delete.status_code == 200
    assert after_delete.json()["total"] == 0


def test_summary_cache_hit_skips_db(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When GET task summary finds a cached value.
    Then 200 returns the cached counts without writing a replacement cache entry."""
    register(client)
    headers = login(client)
    workspace_id = create_workspace(client, headers)["id"]

    cached = {
        "workspace_id": workspace_id,
        "total": 99,
        "pending": 99,
        "in_progress": 0,
        "completed": 0,
    }
    monkeypatch.setattr(
        "app.tasks.service.get_cached_summary",
        AsyncMock(return_value=cached),
    )
    set_mock = AsyncMock()
    monkeypatch.setattr("app.tasks.service.set_cached_summary", set_mock)

    response = client.get(summary_url(workspace_id), headers=headers)

    assert response.status_code == 200
    assert response.json() == cached
    set_mock.assert_not_called()


def test_summary_succeeds_when_cache_backend_errors(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When GET task summary has no usable cached value.
    Then 200 falls back to database counts and returns the live summary."""
    register(client)
    headers = login(client)
    workspace_id = create_workspace(client, headers)["id"]

    created = post_tasks(
        client, workspace_id, headers, [{"title": "Still counted"}]
    )
    assert created.status_code == 201, created.text

    monkeypatch.setattr(
        "app.tasks.service.get_cached_summary",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        "app.tasks.service.set_cached_summary",
        AsyncMock(),
    )

    response = client.get(summary_url(workspace_id), headers=headers)

    assert response.status_code == 200
    assert response.json() == {
        "workspace_id": workspace_id,
        "total": 1,
        "pending": 1,
        "in_progress": 0,
        "completed": 0,
    }


def test_mutation_calls_cache_invalidation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When a task is created, updated, or deleted.
    Then each mutation invalidates the workspace summary cache."""
    register(client)
    headers = login(client)
    workspace_id = create_workspace(client, headers)["id"]

    invalidate_mock = AsyncMock()
    monkeypatch.setattr(
        "app.tasks.service.invalidate_summary_cache", invalidate_mock
    )

    created = post_tasks(
        client, workspace_id, headers, [{"title": "Invalidate me"}]
    )
    assert created.status_code == 201, created.text
    task_id = created.json()[0]["id"]

    assert invalidate_mock.await_count >= 1
    assert any(
        call.args and str(call.args[0]) == workspace_id
        for call in invalidate_mock.await_args_list
    )

    invalidate_mock.reset_mock()
    patched = client.patch(
        tasks_url(workspace_id, task_id),
        json={"status": "completed"},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert invalidate_mock.await_count >= 1

    invalidate_mock.reset_mock()
    deleted = delete_tasks(client, workspace_id, headers, [task_id])
    assert deleted.status_code == 204
    assert invalidate_mock.await_count >= 1
