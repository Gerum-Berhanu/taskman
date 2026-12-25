import logging
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from celery.exceptions import OperationalError
from fastapi.testclient import TestClient
from redis.exceptions import RedisError

from app.core.config import settings
from tests.integrated.helpers import (
    FIXED_OTP,
    PASSWORD,
    login,
    register,
    start_register,
)


def test_register_and_reject_duplicate_email(client: TestClient) -> None:
    """When POST /auth/register for an email that already completed verification.
    Then 409 with detail Account with this email already exists."""
    user = register(client)

    assert UUID(user["id"])
    assert user["email"] == "alice@example.com"
    assert "is_active" in user
    assert "created_at" in user

    duplicate = client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": PASSWORD},
    )

    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "Account with this email already exists"


def test_start_registration_returns_202_ticket(client: TestClient) -> None:
    """When POST /auth/register starts registration for a new email.
    Then 202 returns a registration ID and prompts for the emailed verification code."""
    body = start_register(client, email="otp-start@example.com")

    assert body["status"] == "pending"
    assert body["message"] == "Check your email for a verification code"
    assert body["data"]["registration_id"]


def test_verify_registration_creates_user_and_allows_login(client: TestClient) -> None:
    """When POST /auth/register/verify receives the correct OTP.
    Then 201 creates the user and the new credentials can log in."""
    user = register(client, email="otp-ok@example.com")

    assert user["email"] == "otp-ok@example.com"
    assert login(client, email="otp-ok@example.com")


def test_verify_rejects_bad_otp(client: TestClient) -> None:
    """When POST /auth/register/verify receives the wrong OTP for a pending ticket.
    Then 400 Invalid or expired registration code is returned."""
    pending = start_register(client, email="otp-bad@example.com")

    with patch(
        "app.users.jobs.send_welcome_email",
        return_value="Welcome to Taskman",
    ):
        response = client.post(
            "/auth/register/verify",
            json={
                "registration_id": pending["data"]["registration_id"],
                "otp": "000000",
            },
        )

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "Invalid or expired registration code"


def test_verify_rejects_unknown_ticket(client: TestClient) -> None:
    """When POST /auth/register/verify receives an unknown registration ID.
    Then 400 Invalid or expired registration code is returned."""
    with patch(
        "app.users.jobs.send_welcome_email",
        return_value="Welcome to Taskman",
    ):
        response = client.post(
            "/auth/register/verify",
            json={"registration_id": str(uuid4()), "otp": FIXED_OTP},
        )

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "Invalid or expired registration code"


def test_start_rejects_duplicate_email_after_verify(client: TestClient) -> None:
    """When POST /auth/register uses an email that already completed verification.
    Then 409 Account with this email already exists is returned."""
    register(client, email="otp-dup@example.com")

    with (
        patch("app.users.service.generate_registration_otp", return_value=FIXED_OTP),
        patch(
            "app.users.jobs.send_registration_otp_email",
            return_value="Your Taskman verification code",
        ),
    ):
        duplicate = client.post(
            "/auth/register",
            json={"email": "otp-dup@example.com", "password": PASSWORD},
        )

    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["detail"] == "Account with this email already exists"


def test_attempts_exceeded_clears_ticket(client: TestClient) -> None:
    """When POST /auth/register/verify exceeds the ticket's wrong-OTP attempt limit.
    Then 400 Registration attempts exceeded is returned after prior invalid-code responses."""
    pending = start_register(client, email="otp-cap@example.com")
    registration_id = pending["data"]["registration_id"]
    max_attempts = settings.registration_otp_max_attempts

    for _ in range(max_attempts):
        with patch(
            "app.users.jobs.send_welcome_email",
            return_value="Welcome to Taskman",
        ):
            bad = client.post(
                "/auth/register/verify",
                json={"registration_id": registration_id, "otp": "000000"},
            )
        assert bad.status_code == 400
        assert bad.json()["detail"] == "Invalid or expired registration code"

    with patch(
        "app.users.jobs.send_welcome_email",
        return_value="Welcome to Taskman",
    ):
        exceeded = client.post(
            "/auth/register/verify",
            json={"registration_id": registration_id, "otp": "000000"},
        )

    assert exceeded.status_code == 400, exceeded.text
    assert exceeded.json()["detail"] == "Registration attempts exceeded"


def test_verify_redis_failure_is_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When POST /auth/register/verify cannot read its pending ticket from Redis.
    Then 503 Service temporarily unavailable is returned."""
    pending = start_register(client, email="otp-redis@example.com")

    async def _boom(*_args, **_kwargs):
        raise RedisError("redis down")

    monkeypatch.setattr(
        "app.users.service.get_pending",
        _boom,
    )

    response = client.post(
        "/auth/register/verify",
        json={
            "registration_id": pending["data"]["registration_id"],
            "otp": FIXED_OTP,
        },
    )

    assert response.status_code == 503, response.text
    assert response.json()["detail"] == "Service temporarily unavailable"


def test_start_broker_publish_failure_is_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When POST /auth/register cannot publish the OTP email job.
    Then 503 Service temporarily unavailable is returned."""

    def boom(*_args, **_kwargs):
        raise OperationalError("broker down")

    monkeypatch.setattr(
        "app.users.service.send_registration_otp_email_task.delay",
        boom,
    )

    with patch("app.users.service.generate_registration_otp", return_value=FIXED_OTP):
        response = client.post(
            "/auth/register",
            json={"email": "otp-broker@example.com", "password": PASSWORD},
        )

    assert response.status_code == 503, response.text
    assert response.json()["detail"] == "Service temporarily unavailable"


def test_verify_welcome_broker_failure_still_201(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Welcome .delay is after_commit; broker errors must not change HTTP."""
    pending = start_register(client, email="otp-welcome-broker@example.com")

    def boom(*_args, **_kwargs):
        raise OperationalError("broker down")

    monkeypatch.setattr(
        "app.users.service.send_welcome_email_task.delay",
        boom,
    )

    with caplog.at_level(logging.ERROR):
        response = client.post(
            "/auth/register/verify",
            json={
                "registration_id": pending["data"]["registration_id"],
                "otp": FIXED_OTP,
            },
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert body["message"] == "User registered successfully"
    assert body["data"]["email"] == "otp-welcome-broker@example.com"
    assert any("after_commit_failed" in record.message for record in caplog.records)


def test_register_allows_any_domain_when_allowlist_empty(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When POST /auth/register uses any email domain with an empty allowlist.
    Then 202 creates a pending registration ticket."""
    monkeypatch.setattr(settings, "allowed_email_domains", frozenset())
    registration_id = uuid4()

    with (
        patch("app.users.service.generate_registration_otp", return_value=FIXED_OTP),
        patch(
            "app.users.service.create_pending",
            new_callable=AsyncMock,
            return_value=registration_id,
        ) as create_pending,
        patch("app.users.service.send_registration_otp_email_task.delay"),
    ):
        response = client.post(
            "/auth/register",
            json={"email": "anyone@example.com", "password": PASSWORD},
        )

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "pending"
    assert body["message"]
    assert body["data"]["registration_id"] == str(registration_id)
    create_pending.assert_awaited_once()


def test_register_allows_domain_on_allowlist(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When POST /auth/register uses a domain on the configured allowlist.
    Then 202 creates a pending registration ticket."""
    monkeypatch.setattr(settings, "allowed_email_domains", frozenset({"gmail.com"}))
    registration_id = uuid4()

    with (
        patch("app.users.service.generate_registration_otp", return_value=FIXED_OTP),
        patch(
            "app.users.service.create_pending",
            new_callable=AsyncMock,
            return_value=registration_id,
        ) as create_pending,
        patch("app.users.service.send_registration_otp_email_task.delay"),
    ):
        response = client.post(
            "/auth/register",
            json={"email": "user@gmail.com", "password": PASSWORD},
        )

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "pending"
    assert body["message"]
    assert body["data"]["registration_id"] == str(registration_id)
    create_pending.assert_awaited_once()


def test_register_rejects_domain_outside_allowlist(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When POST /auth/register uses a domain outside the configured allowlist.
    Then 422 validation fails and no pending ticket is created."""
    monkeypatch.setattr(settings, "allowed_email_domains", frozenset({"gmail.com"}))

    with patch(
        "app.users.service.create_pending", new_callable=AsyncMock
    ) as create_pending:
        response = client.post(
            "/auth/register",
            json={"email": "user@yahoo.com", "password": PASSWORD},
        )

    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert isinstance(detail, list)
    assert any("Email domain is not allowed" in err.get("msg", "") for err in detail)
    create_pending.assert_not_awaited()
