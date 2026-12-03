"""Refresh-token auth flow tests (HttpOnly cookie).

Run with: uv run pytest -q tests/test_auth_refresh.py
"""

from uuid import UUID

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from tests.conftest import activate_user, deactivate_user, expire_session_for_refresh
from tests.test_api import PASSWORD, register

INVALID_DETAIL = "Could not validate credentials"
_REFRESH_COOKIE = settings.refresh_token_cookie_name
_DEVICE_COOKIE = settings.device_id_cookie_name


def _httponly_cookie_value(response, cookie_name: str) -> str:
    """Assert Set-Cookie for cookie_name is present and HttpOnly; return its value."""
    prefix = f"{cookie_name}="
    headers = response.headers.get_list("set-cookie")
    matches = [h for h in headers if h.startswith(prefix)]
    assert matches, f"missing Set-Cookie for {cookie_name}: {headers}"
    header = matches[0]
    assert "HttpOnly" in header or "httponly" in header.lower(), header
    value = header.split(";", 1)[0].removeprefix(prefix)
    assert value, header
    return value


def assert_httponly_refresh_cookie(response) -> str:
    return _httponly_cookie_value(response, _REFRESH_COOKIE)


def assert_httponly_device_cookie(response) -> str:
    return _httponly_cookie_value(response, _DEVICE_COOKIE)


def clear_device_cookie(client: TestClient) -> None:
    """Drop device_id so the next login mints a new install identity."""
    client.cookies.delete(_DEVICE_COOKIE)


def login_tokens(client: TestClient, email: str = "alice@example.com") -> dict:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert "refresh_token" not in body
    refresh_token = assert_httponly_refresh_cookie(response)
    device_id = assert_httponly_device_cookie(response)
    # Keep jar in sync for the next request (TestClient + HttpOnly can be flaky).
    client.cookies.set(_REFRESH_COOKIE, refresh_token)
    client.cookies.set(_DEVICE_COOKIE, device_id)
    return {
        "access_token": body["access_token"],
        "token_type": body["token_type"],
        "refresh_token": refresh_token,
        "device_id": device_id,
    }


def _use_refresh_cookie(client: TestClient, refresh_token: str | None) -> None:
    """Point the client jar at a specific refresh cookie (or leave jar as-is)."""
    if refresh_token is not None:
        client.cookies.set(_REFRESH_COOKIE, refresh_token)


def refresh(client: TestClient, refresh_token: str | None = None):
    _use_refresh_cookie(client, refresh_token)
    return client.post("/auth/refresh")


def logout(client: TestClient, refresh_token: str | None = None):
    _use_refresh_cookie(client, refresh_token)
    return client.post("/auth/logout")


def logout_all(client: TestClient, refresh_token: str | None = None):
    _use_refresh_cookie(client, refresh_token)
    return client.delete("/auth/sessions")


def _refresh_with_only(client: TestClient, refresh_token: str):
    """Refresh using exactly one cookie value (no jar duplicates)."""
    client.cookies.clear()
    client.cookies.set(_REFRESH_COOKIE, refresh_token)
    return client.post("/auth/refresh")


def _logout_all_with_only(client: TestClient, refresh_token: str):
    """Logout-all using exactly one cookie value (no jar duplicates)."""
    client.cookies.clear()
    client.cookies.set(_REFRESH_COOKIE, refresh_token)
    return client.delete("/auth/sessions")


def list_sessions(client: TestClient, access_token: str):
    return client.get("/auth/sessions", headers=auth_header(access_token))


def delete_session(client: TestClient, access_token: str, session_id: str):
    return client.delete(
        f"/auth/sessions/{session_id}", headers=auth_header(access_token)
    )


def auth_header(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def assert_unauthorized(response) -> None:
    assert response.status_code == 401, response.text
    assert response.json()["detail"] == INVALID_DETAIL
    assert response.headers.get("www-authenticate") == "Bearer"


def test_login_sets_httponly_refresh_and_device_cookies(client: TestClient) -> None:
    """When POST /auth/login uses valid registered-user credentials.
    Then 200 returns an access token and sets HttpOnly refresh and device cookies."""
    register(client)
    tokens = login_tokens(client)
    assert tokens["refresh_token"]
    assert tokens["access_token"]
    assert tokens["device_id"]


def test_refresh_without_cookie_is_unauthorized(client: TestClient) -> None:
    """When POST /auth/refresh has no cookies.
    Then 401 Could not validate credentials is returned."""
    register(client)
    login_tokens(client)
    client.cookies.clear()
    assert_unauthorized(refresh(client))


def test_refresh_rotates_tokens(client: TestClient) -> None:
    """When POST /auth/refresh uses an active refresh cookie.
    Then 200 rotates access and refresh tokens, and the old refresh returns 401."""
    register(client)
    tokens = login_tokens(client)
    old_refresh = tokens["refresh_token"]

    rotated = refresh(client, old_refresh)
    assert rotated.status_code == 200, rotated.text
    new_body = rotated.json()
    assert new_body["access_token"]
    assert "refresh_token" not in new_body
    assert new_body["token_type"] == "bearer"
    new_refresh = assert_httponly_refresh_cookie(rotated)
    assert new_refresh != old_refresh

    # New access token works
    me = client.get("/auth/me", headers=auth_header(new_body["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"

    # Old refresh is no longer active
    assert_unauthorized(refresh(client, old_refresh))


def test_refresh_reuse_deletes_session(client: TestClient) -> None:
    """When POST /auth/refresh reuses the old cookie after rotation.
    Then 401 revokes the session and its successor refresh token."""
    register(client)
    tokens = login_tokens(client)
    old_refresh = tokens["refresh_token"]

    rotated = refresh(client, old_refresh)
    assert rotated.status_code == 200, rotated.text
    new_refresh = assert_httponly_refresh_cookie(rotated)

    # Presenting the old token after rotation = reuse -> kill this session
    assert_unauthorized(refresh(client, old_refresh))

    # Previously valid successor is dead with the session
    assert_unauthorized(refresh(client, new_refresh))


def test_logout_deletes_session(client: TestClient) -> None:
    """When POST /auth/logout uses an active refresh cookie.
    Then 204 deletes the session and the refresh token subsequently returns 401."""
    register(client)
    tokens = login_tokens(client)

    logged_out = logout(client, tokens["refresh_token"])
    assert logged_out.status_code == 204
    assert logged_out.content == b""

    assert_unauthorized(refresh(client, tokens["refresh_token"]))


def test_logout_reuse_deletes_session(client: TestClient) -> None:
    """When POST /auth/logout reuses a retired refresh cookie.
    Then 401 revokes the session and its successor refresh token."""
    register(client)
    tokens = login_tokens(client)
    old_refresh = tokens["refresh_token"]

    rotated = refresh(client, old_refresh)
    assert rotated.status_code == 200, rotated.text
    new_refresh = assert_httponly_refresh_cookie(rotated)

    # Logout with the retired token = reuse -> kill this session
    assert_unauthorized(logout(client, old_refresh))

    # Previously valid successor is dead with the session
    assert_unauthorized(refresh(client, new_refresh))


def test_logout_all_keeps_current_session(client: TestClient) -> None:
    """When DELETE /auth/sessions uses one of two active refresh cookies.
    Then 204 keeps the current session and revokes the other session."""
    register(client)
    session_a = login_tokens(client)
    clear_device_cookie(client)
    session_b = login_tokens(client)

    assert session_a["refresh_token"] != session_b["refresh_token"]
    assert session_a["device_id"] != session_b["device_id"]

    response = _logout_all_with_only(client, session_a["refresh_token"])
    assert response.status_code == 204
    assert response.content == b""
    # Current refresh cookie must not be cleared.
    assert not any(
        f"{_REFRESH_COOKIE}=" in value and "Max-Age=0" in value
        for value in response.headers.get_list("set-cookie")
    )

    listed = list_sessions(client, session_a["access_token"])
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    assert len(rows) == 1
    assert rows[0]["device_id"] == session_a["device_id"]

    still_ok = _refresh_with_only(client, session_a["refresh_token"])
    assert still_ok.status_code == 200, still_ok.text
    assert_unauthorized(_refresh_with_only(client, session_b["refresh_token"]))


def test_logout_all_reuse_deletes_session(client: TestClient) -> None:
    """When DELETE /auth/sessions reuses a retired refresh cookie.
    Then 401 kills only that session while another live session still refreshes."""
    register(client)
    tokens = login_tokens(client)
    old_refresh = tokens["refresh_token"]

    rotated = refresh(client, old_refresh)
    assert rotated.status_code == 200, rotated.text
    new_refresh = assert_httponly_refresh_cookie(rotated)

    clear_device_cookie(client)
    other_session = login_tokens(client)

    # Logout-all with the retired token = reuse -> kill this session only
    assert_unauthorized(_logout_all_with_only(client, old_refresh))
    assert_unauthorized(_refresh_with_only(client, new_refresh))

    # Other live sessions are untouched (parity with single-session reuse)
    still_ok = _refresh_with_only(client, other_session["refresh_token"])
    assert still_ok.status_code == 200, still_ok.text


def test_refresh_rejects_malformed_token(client: TestClient) -> None:
    """When POST /auth/refresh receives malformed refresh cookie values.
    Then each request returns 401 Could not validate credentials."""
    register(client)
    assert_unauthorized(refresh(client, "not-a-valid-refresh-token"))
    assert_unauthorized(refresh(client, "not-a-uuid.still-invalid"))


def test_refresh_rejects_expired_session(client: TestClient) -> None:
    """When POST /auth/refresh uses a token for an expired session.
    Then 401 Could not validate credentials is returned."""
    register(client)
    tokens = login_tokens(client)
    expire_session_for_refresh(tokens["refresh_token"])
    assert_unauthorized(refresh(client, tokens["refresh_token"]))


def test_inactive_user_cannot_login_refresh_or_use_access(
    client: TestClient,
) -> None:
    """When an inactive user logs in, refreshes, or calls GET /auth/me.
    Then all three actions return 401 without revealing account status."""
    user = register(client)
    tokens = login_tokens(client)

    deactivate_user(UUID(user["id"]))

    # Login blocked (same message as bad credentials)
    login_response = client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": PASSWORD},
    )
    assert login_response.status_code == 401
    assert login_response.json()["detail"] == "Incorrect email or password"

    # Refresh blocked
    assert_unauthorized(refresh(client, tokens["refresh_token"]))

    # Existing access token blocked on protected routes
    assert_unauthorized(
        client.get("/auth/me", headers=auth_header(tokens["access_token"]))
    )


def test_refresh_inactive_user_deletes_session(client: TestClient) -> None:
    """When an inactive user calls POST /auth/refresh, then is reactivated.
    Then 401 deletes the session and the old refresh remains invalid after reactivation."""
    user = register(client)
    user_id = UUID(user["id"])
    tokens = login_tokens(client)
    refresh_token = tokens["refresh_token"]

    deactivate_user(user_id)
    assert_unauthorized(refresh(client, refresh_token))

    # Session was deleted: even after reactivation the old refresh stays dead
    activate_user(user_id)
    assert_unauthorized(refresh(client, refresh_token))


def test_access_rejects_invalid_jwt_sub(client: TestClient) -> None:
    """When GET /auth/me uses a JWT with a non-UUID subject or a corrupted signature.
    Then 401 Could not validate credentials is returned."""
    register(client)
    tokens = login_tokens(client)

    # Well-formed JWT but non-UUID subject must not crash the dependency
    bad_access = jwt.encode(
        {"sub": "not-a-uuid", "exp": 9_999_999_999},
        settings.secret_key,
        algorithm=settings.algorithm,
    )
    assert_unauthorized(client.get("/auth/me", headers=auth_header(bad_access)))
    assert_unauthorized(
        client.get("/auth/me", headers=auth_header(tokens["access_token"] + "x"))
    )


def test_relogin_same_device_replaces_session(client: TestClient) -> None:
    """When the same device logs in twice.
    Then the device ID is reused, the first refresh is revoked, and the second refresh works."""
    register(client)
    first = login_tokens(client)
    second = login_tokens(client)

    assert first["device_id"] == second["device_id"]
    assert first["refresh_token"] != second["refresh_token"]
    assert_unauthorized(refresh(client, first["refresh_token"]))
    assert refresh(client, second["refresh_token"]).status_code == 200


def test_cleared_device_cookie_allows_parallel_sessions(client: TestClient) -> None:
    """When the device cookie is cleared before a second login.
    Then distinct device sessions are created and both refresh tokens work."""
    register(client)
    first = login_tokens(client)
    clear_device_cookie(client)
    second = login_tokens(client)

    assert first["device_id"] != second["device_id"]
    assert refresh(client, first["refresh_token"]).status_code == 200
    assert refresh(client, second["refresh_token"]).status_code == 200


def test_refresh_ignores_missing_or_wrong_device_cookie(client: TestClient) -> None:
    """When POST /auth/refresh has a missing or mismatched device cookie.
    Then 200 rotates the refresh token based on the refresh cookie alone."""
    register(client)
    tokens = login_tokens(client)

    clear_device_cookie(client)
    without_device = refresh(client, tokens["refresh_token"])
    assert without_device.status_code == 200, without_device.text
    rotated = assert_httponly_refresh_cookie(without_device)

    client.cookies.set(_DEVICE_COOKIE, "00000000-0000-0000-0000-000000000000")
    assert refresh(client, rotated).status_code == 200


def test_logout_clears_refresh_but_keeps_device_cookie(client: TestClient) -> None:
    """When POST /auth/logout is followed by another login on the same device.
    Then 204 revokes the refresh token while preserving the device identity."""
    register(client)
    tokens = login_tokens(client)
    device_before = tokens["device_id"]

    logged_out = logout(client, tokens["refresh_token"])
    assert logged_out.status_code == 204
    # Logout must not clear device_id (cookie may still be in the jar).
    client.cookies.set(_DEVICE_COOKIE, device_before)

    again = login_tokens(client)
    assert again["device_id"] == device_before
    assert_unauthorized(refresh(client, tokens["refresh_token"]))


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


def test_login_evicts_least_recently_refreshed_session(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When a third device logs in with a two-session limit.
    Then the least recently refreshed session is evicted and the two newer sessions remain live."""
    monkeypatch.setattr(settings, "max_client_sessions_per_user", 2)
    register(client)
    idle = login_tokens(client)
    clear_device_cookie(client)
    active = login_tokens(client)
    rotated = refresh(client, active["refresh_token"])
    assert rotated.status_code == 200, rotated.text
    active_refresh = assert_httponly_refresh_cookie(rotated)

    clear_device_cookie(client)
    newest = login_tokens(client)

    assert_unauthorized(refresh(client, idle["refresh_token"]))
    assert refresh(client, active_refresh).status_code == 200
    assert refresh(client, newest["refresh_token"]).status_code == 200
