from uuid import UUID

from fastapi.testclient import TestClient

from tests.integrated.conftest import (
    activate_user,
    deactivate_user,
    expire_session_for_refresh,
)
from tests.integrated.helpers import (
    _DEVICE_COOKIE,
    assert_httponly_refresh_cookie,
    assert_unauthorized,
    auth_header,
    clear_device_cookie,
    login_tokens,
    refresh,
    register,
)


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
