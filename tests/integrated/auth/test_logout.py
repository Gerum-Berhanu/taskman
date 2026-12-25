from fastapi.testclient import TestClient

from tests.integrated.helpers import (
    _DEVICE_COOKIE,
    _REFRESH_COOKIE,
    _logout_all_with_only,
    _refresh_with_only,
    assert_httponly_refresh_cookie,
    assert_unauthorized,
    clear_device_cookie,
    list_sessions,
    login_tokens,
    logout,
    refresh,
    register,
)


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
