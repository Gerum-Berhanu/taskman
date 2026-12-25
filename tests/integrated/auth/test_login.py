from uuid import UUID

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from tests.integrated.conftest import deactivate_user
from tests.integrated.helpers import (
    PASSWORD,
    assert_httponly_refresh_cookie,
    assert_unauthorized,
    auth_header,
    clear_device_cookie,
    login,
    login_tokens,
    refresh,
    register,
)


def test_login_and_read_current_user(client: TestClient) -> None:
    """When POST /auth/login then GET /auth/me with the access token.
    Then 200 returns the active user's public profile with a UTC created_at."""
    register(client)
    headers = login(client)

    response = client.get("/auth/me", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "alice@example.com"
    assert set(body) == {"id", "email", "is_active", "created_at"}
    assert "hashed_password" not in body
    assert "password" not in body
    # Timezone-aware UTC (Z or +00:00), not a naive local timestamp
    assert body["created_at"].endswith("Z") or body["created_at"].endswith("+00:00")


def test_login_rejects_invalid_password(client: TestClient) -> None:
    """When POST /auth/login for a registered user with the wrong password.
    Then 401 Incorrect email or password with a Bearer challenge."""
    register(client)

    response = client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": "wrongpass"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"
    assert response.headers["www-authenticate"] == "Bearer"


def test_current_user_rejects_invalid_token(client: TestClient) -> None:
    """When GET /auth/me with an invalid bearer token.
    Then 401 Could not validate credentials with a Bearer challenge."""
    response = client.get(
        "/auth/me",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Could not validate credentials"
    assert response.headers["www-authenticate"] == "Bearer"


def test_login_sets_httponly_refresh_and_device_cookies(client: TestClient) -> None:
    """When POST /auth/login uses valid registered-user credentials.
    Then 200 returns an access token and sets HttpOnly refresh and device cookies."""
    register(client)
    tokens = login_tokens(client)
    assert tokens["refresh_token"]
    assert tokens["access_token"]
    assert tokens["device_id"]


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
