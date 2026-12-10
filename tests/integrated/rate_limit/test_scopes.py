"""Scoped dependency rate-limit tests; suite keeps RATE_LIMIT_ENABLED=false."""

import pytest
from fastapi.params import Depends as DependsParam
from fastapi.testclient import TestClient
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.config import settings
from app.rate_limit.algorithm import HITTERS
from app.rate_limit.dependencies import (
    AuthLoginLimit,
    AuthLogoutLimit,
    DomainExportLimit,
    DomainWriteLimit,
)
from tests.integrated.helpers import create_workspace, login, post_tasks, register, tasks_url
from tests.integrated.helpers import login_tokens, logout, logout_all, refresh


def _dep_instance(dep: DependsParam):
    """Return the Require*Limit instance wrapped by Depends(...)."""
    return dep.dependency


def _flush_rate_limit_keys() -> None:
    client = Redis.from_url(settings.redis_rate_limit_url, decode_responses=True)
    try:
        keys = list(client.scan_iter(match="rl:*"))
        if keys:
            client.delete(*keys)
    finally:
        client.close()


@pytest.fixture
def enable_rate_limits(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Turn limiting on only for tests that request this fixture (after Redis is up)."""
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    _flush_rate_limit_keys()


def _assert_rate_limited(response) -> None:
    assert response.status_code == 429, response.text
    assert response.json() == {"detail": "Too many requests"}
    retry_after = response.headers.get("Retry-After")
    assert retry_after is not None
    assert float(retry_after) >= 1


def test_health_is_not_rate_limited(
    client: TestClient, enable_rate_limits: None
) -> None:
    """When GET /health is called repeatedly while rate limits are enabled.
    Then every request returns 200."""
    for _ in range(5):
        response = client.get("/health")
        assert response.status_code == 200


def test_auth_login_returns_429_with_retry_after(
    client: TestClient, enable_rate_limits: None
) -> None:
    # token_bucket auth.login: burst of `limit`, then deny.
    """When POST /auth/login exhausts the auth.login token bucket.
    Then the next request returns 429 Too many requests with Retry-After."""
    from app.rate_limit.dependencies import SCOPES

    login_limit = SCOPES["auth.login"].limit
    for _ in range(login_limit):
        response = client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": "wrong"},
        )
        assert response.status_code == 401, response.text

    blocked = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "wrong"},
    )
    _assert_rate_limited(blocked)


def test_auth_register_and_refresh_do_not_share_login_counter(
    client: TestClient, enable_rate_limits: None
) -> None:
    # Burn auth.login; auth.register is a different Redis key.
    """When auth.login is exhausted, then registration and refresh use their own counters.
    Then POST /auth/register returns 202 and POST /auth/refresh returns 200."""
    from app.rate_limit.dependencies import SCOPES

    login_limit = SCOPES["auth.login"].limit
    for _ in range(login_limit):
        assert (
            client.post(
                "/auth/login",
                json={"email": "nobody@example.com", "password": "wrong"},
            ).status_code
            == 401
        )
    _assert_rate_limited(
        client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": "wrong"},
        )
    )

    registered = client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": "password123"},
    )
    assert registered.status_code == 202, registered.text

    # Fresh counters so full register + login_tokens can succeed; then prove refresh != login.
    _flush_rate_limit_keys()
    register(client, email="alice@example.com")
    tokens = login_tokens(client, email="alice@example.com")
    # login_tokens spent 1 token; burn the rest of the auth.login bucket.
    for _ in range(login_limit - 1):
        assert (
            client.post(
                "/auth/login",
                json={"email": "alice@example.com", "password": "wrong"},
            ).status_code
            == 401
        )
    _assert_rate_limited(
        client.post(
            "/auth/login",
            json={"email": "alice@example.com", "password": "wrong"},
        )
    )
    refreshed = refresh(client, tokens["refresh_token"])
    assert refreshed.status_code == 200, refreshed.text
    assert "refresh_token" not in refreshed.json()


def test_auth_logout_shared_by_logout_and_logout_all(
    client: TestClient,
    enable_rate_limits: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When POST /auth/logout and DELETE /auth/sessions consume the shared auth.logout budget.
    Then the next logout returns 429 with Retry-After."""
    monkeypatch.setattr(_dep_instance(AuthLogoutLimit), "limit", 2)

    register(client, email="alice@example.com")
    tokens = login_tokens(client, email="alice@example.com")
    _flush_rate_limit_keys()

    assert logout(client, tokens["refresh_token"]).status_code == 204
    # Second hit shares auth.logout whether or not the token is still valid.
    assert logout_all(client, tokens["refresh_token"]).status_code in {204, 401}

    blocked = logout(client, tokens["refresh_token"])
    _assert_rate_limited(blocked)


def test_domain_write_routes_share_budget(
    client: TestClient,
    enable_rate_limits: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When workspace and task creation consume the shared domain.write budget.
    Then the next task create returns 429 with Retry-After."""
    monkeypatch.setattr(_dep_instance(DomainWriteLimit), "limit", 2)

    register(client)
    headers = login(client)
    _flush_rate_limit_keys()

    workspace = create_workspace(client, headers)
    created = post_tasks(
        client, workspace["id"], headers, [{"title": "One"}]
    )
    assert created.status_code == 201, created.text

    blocked = post_tasks(
        client, workspace["id"], headers, [{"title": "Two"}]
    )
    _assert_rate_limited(blocked)


def test_domain_read_separate_from_domain_write(
    client: TestClient,
    enable_rate_limits: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When domain.write is exhausted and GET /workspaces uses domain.read.
    Then the write returns 429 while the read returns 200."""
    monkeypatch.setattr(_dep_instance(DomainWriteLimit), "limit", 1)

    register(client)
    headers = login(client)
    _flush_rate_limit_keys()

    workspace = create_workspace(client, headers)
    blocked_write = post_tasks(
        client, workspace["id"], headers, [{"title": "Blocked"}]
    )
    _assert_rate_limited(blocked_write)

    listed = client.get("/workspaces", headers=headers)
    assert listed.status_code == 200, listed.text


def test_domain_export_separate_from_domain_write(
    client: TestClient,
    enable_rate_limits: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When domain.write is exhausted and task export uses domain.export.
    Then the first export returns 202 and the second returns 429 with Retry-After."""
    monkeypatch.setattr(_dep_instance(DomainWriteLimit), "limit", 1)
    monkeypatch.setattr(_dep_instance(DomainExportLimit), "limit", 1)

    async def fake_run(*, workspace_id, to_email: str, actor_id: str | None = None) -> None:
        return None

    monkeypatch.setattr("app.tasks.jobs.run_tasks_export", fake_run)

    register(client)
    headers = login(client)
    _flush_rate_limit_keys()

    workspace = create_workspace(client, headers)

    blocked_write = post_tasks(
        client, workspace["id"], headers, [{"title": "Blocked"}]
    )
    _assert_rate_limited(blocked_write)

    # Export uses domain.export, not domain.write.
    first = client.post(
        f"/workspaces/{workspace['id']}/tasks/export",
        headers=headers,
    )
    assert first.status_code == 202, first.text
    first_body = first.json()
    assert first_body["status"] == "accepted"
    assert isinstance(first_body.get("message"), str) and first_body["message"]

    blocked_export = client.post(
        f"/workspaces/{workspace['id']}/tasks/export",
        headers=headers,
    )
    _assert_rate_limited(blocked_export)


def test_kill_switch_disables_limits(
    client: TestClient,
    enable_rate_limits: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When POST /auth/login is repeated with rate limiting disabled.
    Then requests reach authentication and return 401 instead of 429."""
    monkeypatch.setattr(settings, "rate_limit_enabled", False)

    for _ in range(5):
        response = client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": "wrong"},
        )
        assert response.status_code == 401


def test_fail_closed_when_hit_raises(
    client: TestClient,
    enable_rate_limits: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the auth.login rate-limit backend raises a Redis connection error.
    Then POST /auth/login returns 503 Service temporarily unavailable."""
    algorithm = _dep_instance(AuthLoginLimit).algorithm

    async def boom(**_kwargs):
        raise RedisConnectionError("redis down")

    monkeypatch.setattr(HITTERS[algorithm], "hit", boom)

    response = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "wrong"},
    )
    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}


def test_non_backend_errors_are_not_swallowed(
    client: TestClient,
    enable_rate_limits: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the auth.login rate-limit algorithm raises a programming error.
    Then POST /auth/login propagates the ValueError."""
    algorithm = _dep_instance(AuthLoginLimit).algorithm

    async def boom(**_kwargs):
        raise ValueError("programmer error")

    monkeypatch.setattr(HITTERS[algorithm], "hit", boom)

    with pytest.raises(ValueError, match="programmer error"):
        client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": "wrong"},
        )
