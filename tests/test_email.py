"""Welcome-email mailer and register hook tests (no real SMTP/Resend)."""

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import EmailProvider, EmailSettings
from app.infrastructure.email.mails import send_mail, send_welcome_email
from tests.test_api import FIXED_OTP, start_register


def test_send_mail_uses_smtp_starttls_login_and_send(monkeypatch: pytest.MonkeyPatch) -> None:
    """When send_mail() uses the SMTP provider with credentials.
    Then it opens SMTP with timeout 30, starts TLS, logs in, and sends the HTML message."""
    monkeypatch.setattr("app.infrastructure.email.mails.settings.email_enabled", True)
    monkeypatch.setattr(
        "app.infrastructure.email.mails.settings.email_provider", EmailProvider.SMTP
    )
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_host", "smtp.example.com")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_port", 587)
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_user", "user@example.com")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_password", "secret")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.email_from", "from@example.com")

    smtp_instance = MagicMock()
    smtp_cm = MagicMock()
    smtp_cm.__enter__.return_value = smtp_instance
    smtp_cm.__exit__.return_value = None

    with patch(
        "app.infrastructure.email.providers.smtp.smtplib.SMTP", return_value=smtp_cm
    ) as smtp_cls:
        send_mail(to="to@example.com", subject="Hello", html="<p>Body text</p>")

    smtp_cls.assert_called_once_with("smtp.example.com", 587, timeout=30)
    smtp_instance.starttls.assert_called_once_with()
    smtp_instance.login.assert_called_once_with("user@example.com", "secret")
    smtp_instance.send_message.assert_called_once()
    sent_msg = smtp_instance.send_message.call_args.args[0]
    assert sent_msg["Subject"] == "Hello"
    assert sent_msg["From"] == "from@example.com"
    assert sent_msg["To"] == "to@example.com"
    assert sent_msg.get_content_type() == "text/html"
    assert "<p>Body text</p>" in sent_msg.get_content()


def test_send_mail_uses_plain_smtp_when_credentials_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mailpit-style: no STARTTLS/login when SMTP_USER/SMTP_PASSWORD are unset."""
    monkeypatch.setattr("app.infrastructure.email.mails.settings.email_enabled", True)
    monkeypatch.setattr(
        "app.infrastructure.email.mails.settings.email_provider", EmailProvider.SMTP
    )
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_host", "127.0.0.1")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_port", 1025)
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_user", "")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_password", "")
    monkeypatch.setattr(
        "app.infrastructure.email.providers.smtp.settings.email_from",
        "taskman@localhost",
    )

    smtp_instance = MagicMock()
    smtp_cm = MagicMock()
    smtp_cm.__enter__.return_value = smtp_instance
    smtp_cm.__exit__.return_value = None

    with patch(
        "app.infrastructure.email.providers.smtp.smtplib.SMTP", return_value=smtp_cm
    ) as smtp_cls:
        send_mail(to="to@example.com", subject="Hello", html="<p>Body text</p>")

    smtp_cls.assert_called_once_with("127.0.0.1", 1025, timeout=30)
    smtp_instance.starttls.assert_not_called()
    smtp_instance.login.assert_not_called()
    smtp_instance.send_message.assert_called_once()
    sent_msg = smtp_instance.send_message.call_args.args[0]
    assert sent_msg["From"] == "taskman@localhost"


def test_send_mail_uses_resend_when_provider_is_resend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When send_mail() uses the Resend provider.
    Then it calls Resend with the configured sender and message, without opening SMTP."""
    monkeypatch.setattr("app.infrastructure.email.mails.settings.email_enabled", True)
    monkeypatch.setattr(
        "app.infrastructure.email.mails.settings.email_provider", EmailProvider.RESEND
    )
    monkeypatch.setattr(
        "app.infrastructure.email.providers.resend.settings.resend_api_key", "re_test_key"
    )
    monkeypatch.setattr(
        "app.infrastructure.email.providers.resend.settings.resend_from",
        "onboarding@resend.dev",
    )

    with (
        patch(
            "app.infrastructure.email.providers.resend.resend.Emails.send",
            return_value={"id": "msg_1"},
        ) as send,
        patch("app.infrastructure.email.providers.smtp.smtplib.SMTP") as smtp_cls,
    ):
        send_mail(to="to@example.com", subject="Hello", html="<p>Body text</p>")

    smtp_cls.assert_not_called()
    send.assert_called_once_with(
        {
            "from": "onboarding@resend.dev",
            "to": ["to@example.com"],
            "subject": "Hello",
            "html": "<p>Body text</p>",
        }
    )


def test_send_mail_uses_smtp_even_when_resend_api_key_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EMAIL_PROVIDER=smtp wins; a leftover Resend key must not select Resend."""
    monkeypatch.setattr("app.infrastructure.email.mails.settings.email_enabled", True)
    monkeypatch.setattr(
        "app.infrastructure.email.mails.settings.email_provider", EmailProvider.SMTP
    )
    monkeypatch.setattr(
        "app.infrastructure.email.mails.settings.resend_api_key", "re_leftover_key"
    )
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_host", "127.0.0.1")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_port", 1025)
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_user", "")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_password", "")
    monkeypatch.setattr(
        "app.infrastructure.email.providers.smtp.settings.email_from",
        "taskman@localhost",
    )

    smtp_instance = MagicMock()
    smtp_cm = MagicMock()
    smtp_cm.__enter__.return_value = smtp_instance
    smtp_cm.__exit__.return_value = None

    with (
        patch(
            "app.infrastructure.email.providers.smtp.smtplib.SMTP", return_value=smtp_cm
        ) as smtp_cls,
        patch("app.infrastructure.email.providers.resend.resend.Emails.send") as resend_send,
    ):
        send_mail(to="to@example.com", subject="Hello", html="<p>Body text</p>")

    smtp_cls.assert_called_once()
    resend_send.assert_not_called()


def test_send_mail_skips_when_email_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """When send_mail() is called while email is disabled.
    Then neither SMTP nor Resend is called."""
    monkeypatch.setattr("app.infrastructure.email.mails.settings.email_enabled", False)

    with (
        patch("app.infrastructure.email.providers.smtp.smtplib.SMTP") as smtp_cls,
        patch("app.infrastructure.email.providers.resend.resend.Emails.send") as resend_send,
    ):
        send_mail(to="to@example.com", subject="Hello", html="<p>Body text</p>")

    smtp_cls.assert_not_called()
    resend_send.assert_not_called()


def test_send_mail_swallows_smtp_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    """When send_mail() encounters an SMTP OSError.
    Then the error is swallowed instead of escaping to the caller."""
    monkeypatch.setattr("app.infrastructure.email.mails.settings.email_enabled", True)
    monkeypatch.setattr(
        "app.infrastructure.email.mails.settings.email_provider", EmailProvider.SMTP
    )
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_host", "smtp.example.com")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_port", 587)
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_user", "user@example.com")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_password", "secret")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.email_from", "from@example.com")

    with patch(
        "app.infrastructure.email.providers.smtp.smtplib.SMTP",
        side_effect=OSError("SMTP down"),
    ):
        send_mail(to="to@example.com", subject="Hello", html="<p>Body text</p>")


def test_email_settings_require_resend_key_when_enabled() -> None:
    """When EmailSettings enables the Resend provider without an API key.
    Then validation raises ValidationError."""
    with pytest.raises(ValidationError):
        EmailSettings(
            _env_file=None,
            email_enabled=True,
            email_provider=EmailProvider.RESEND,
            resend_api_key="",
        )


def test_email_settings_allow_empty_resend_key_for_smtp() -> None:
    """When EmailSettings enables SMTP with an empty Resend API key.
    Then validation succeeds with SMTP selected."""
    settings = EmailSettings(
        _env_file=None,
        email_enabled=True,
        email_provider=EmailProvider.SMTP,
        resend_api_key="",
    )
    assert settings.email_provider is EmailProvider.SMTP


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


def test_register_schedules_welcome_email(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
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
        json={"registration_id": pending["registration_id"], "otp": FIXED_OTP},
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
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_host", "smtp.example.com")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_port", 587)
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_user", "user@example.com")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.smtp_password", "secret")
    monkeypatch.setattr("app.infrastructure.email.providers.smtp.settings.email_from", "from@example.com")

    pending = start_register(client, email="still-created@example.com")

    with patch(
        "app.infrastructure.email.providers.smtp.smtplib.SMTP",
        side_effect=OSError("SMTP down"),
    ):
        response = client.post(
            "/auth/register/verify",
            json={"registration_id": pending["registration_id"], "otp": FIXED_OTP},
        )

    assert response.status_code == 201, response.text
    assert response.json()["email"] == "still-created@example.com"
