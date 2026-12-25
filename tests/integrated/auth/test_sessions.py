from fastapi.testclient import TestClient

from tests.integrated.helpers import (
    assert_unauthorized,
    clear_device_cookie,
    delete_session,
    list_sessions,
    login_tokens,
    refresh,
    register,
)


def test_list_sessions_requires_auth(client: TestClient) -> None:
    """When GET /auth/sessions has no bearer token.
    Then 401 Not authenticated is returned."""
    response = client.get("/auth/sessions")
    assert response.status_code == 401
    # HTTPBearer missing-credentials detail (not InvalidTokenError).
    assert response.json()["detail"] == "Not authenticated"


def test_list_sessions_marks_current_and_stores_metadata(client: TestClient) -> None:
    """When GET /auth/sessions is called from one of two device sessions.
    Then 200 marks the caller current and returns user-agent and IP metadata."""
    register(client)
    client.headers["User-Agent"] = "taskman-test-agent/1.0"
    first = login_tokens(client)
    clear_device_cookie(client)
    second = login_tokens(client)

    listed = list_sessions(client, second["access_token"])
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert len(body) == 2

    by_device = {row["device_id"]: row for row in body}
    assert by_device[second["device_id"]]["is_current"] is True
    assert by_device[first["device_id"]]["is_current"] is False
    for row in body:
        assert row["user_agent"] == "taskman-test-agent/1.0"
        assert row["ip_address"]


def test_delete_session_revokes_other_device(client: TestClient) -> None:
    """When DELETE /auth/sessions/{session_id} targets another device session.
    Then 204 revokes that device while the current session still refreshes."""
    register(client)
    first = login_tokens(client)
    clear_device_cookie(client)
    second = login_tokens(client)

    listed = list_sessions(client, second["access_token"])
    other_id = next(
        row["id"] for row in listed.json() if row["device_id"] == first["device_id"]
    )

    deleted = delete_session(client, second["access_token"], other_id)
    assert deleted.status_code == 204
    assert_unauthorized(refresh(client, first["refresh_token"]))
    assert refresh(client, second["refresh_token"]).status_code == 200


def test_delete_session_current_clears_refresh_cookie(client: TestClient) -> None:
    """When DELETE /auth/sessions/{session_id} targets the current session.
    Then 204 revokes its refresh token and clears the refresh session."""
    register(client)
    tokens = login_tokens(client)
    listed = list_sessions(client, tokens["access_token"])
    current_id = next(row["id"] for row in listed.json() if row["is_current"])

    deleted = delete_session(client, tokens["access_token"], current_id)
    assert deleted.status_code == 204
    assert_unauthorized(refresh(client, tokens["refresh_token"]))


def test_delete_session_other_users_is_not_found(client: TestClient) -> None:
    """When DELETE /auth/sessions/{session_id} targets another user's session.
    Then 404 Session not found is returned."""
    register(client, email="alice@example.com")
    alice = login_tokens(client, email="alice@example.com")
    alice_sessions = list_sessions(client, alice["access_token"]).json()
    alice_session_id = alice_sessions[0]["id"]

    clear_device_cookie(client)
    register(client, email="bob@example.com")
    bob = login_tokens(client, email="bob@example.com")

    response = delete_session(client, bob["access_token"], alice_session_id)
    assert response.status_code == 404
    assert response.json()["detail"] == "Session not found"
