from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import EmailProvider
from app.infrastructure.email.mails import send_welcome_email
from tests.integrated.helpers import FIXED_OTP, start_register


def test_register_schedules_welcome_email(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When POST /auth/register/verify completes registration.
    Then 201 schedules one welcome email to the registered address."""
    calls: list[str] = []

    def _fake_send_welcome(to: str) -> str:
        calls.append(to)
        return "Welcome to Taskman"

    monkeypatch.setattr("app.users.jobs.send_welcome_email", _fake_send_welcome)

    pending = start_register(client, email="welcome@example.com")
    response = client.post(
        "/auth/register/verify",
        json={"registration_id": pending["data"]["registration_id"], "otp": FIXED_OTP},
    )

    assert response.status_code == 201, response.text
    assert calls == ["welcome@example.com"]


def test_register_succeeds_when_smtp_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When POST /auth/register/verify triggers a welcome email while SMTP is down.
    Then registration still returns 201 with the created user's email."""
    monkeypatch.setattr("app.infrastructure.email.mails.settings.email_enabled", True)
    monkeypatch.setattr(
        "app.infrastructure.email.mails.settings.email_provider", EmailProvider.SMTP
    )
    monkeypatch.setattr(
        "app.infrastructure.email.providers.smtp.settings.smtp_host", "smtp.example.com"
    )
    monkeypatch.setattr(
        "app.infrastructure.email.providers.smtp.settings.smtp_port", 587
    )
    monkeypatch.setattr(
        "app.infrastructure.email.providers.smtp.settings.smtp_user", "user@example.com"
    )
    monkeypatch.setattr(
        "app.infrastructure.email.providers.smtp.settings.smtp_password", "secret"
    )
    monkeypatch.setattr(
        "app.infrastructure.email.providers.smtp.settings.email_from",
        "from@example.com",
    )

    pending = start_register(client, email="still-created@example.com")

    with patch(
        "app.infrastructure.email.providers.smtp.smtplib.SMTP",
        side_effect=OSError("SMTP down"),
    ):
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
    assert body["message"]
    assert body["data"]["email"] == "still-created@example.com"


def test_send_welcome_email_loads_template_and_returns_subject(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When send_welcome_email() renders a welcome message for an address.
    Then it sends the expected HTML template and returns Welcome to Taskman."""
    captured: dict[str, str] = {}

    def _fake_send_mail(*, to: str, subject: str, html: str) -> None:
        captured["to"] = to
        captured["subject"] = subject
        captured["html"] = html

    monkeypatch.setattr("app.infrastructure.email.mails.send_mail", _fake_send_mail)

    subject = send_welcome_email("new@example.com")

    assert subject == "Welcome to Taskman"
    assert captured["to"] == "new@example.com"
    assert captured["subject"] == "Welcome to Taskman"
    assert "We are happy to welcome you to Taskman!" in captured["html"]
    assert "Your account is ready." in captured["html"]
    assert "<style>" in captured["html"]
