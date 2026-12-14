"""Email compose helpers (feature flag + transport logging live here)."""

import smtplib

from jinja2 import Environment, PackageLoader, select_autoescape
from resend.exceptions import ResendError

from app.core.config import settings
from app.infrastructure.email.providers.registry import ProviderRegistry
from app.observability.events.infra import EMAIL_SEND_FAILED, EMAIL_SENT, EMAIL_SKIPPED
from app.observability.log_event import EventLogger


logger = EventLogger(__name__)

# Transport failures only; programming errors in callers still propagate.
_SEND_ERRORS = (smtplib.SMTPException, OSError, TimeoutError, ResendError)


_env = Environment(
    loader=PackageLoader("app.infrastructure.email", "templates"),
    autoescape=select_autoescape(["html", "xml"]),
)


def send_mail(
    *,
    to: str,
    subject: str,
    html: str,
    attachment_filename: str | None = None,
    attachment_bytes: bytes | None = None,
    attachment_mime: str = "text/csv",
) -> None:
    """Send one HTML message via EMAIL_PROVIDER.

    No-op when email is disabled. Transport failures are logged, not raised;
    other errors (for example an unknown provider) still propagate.
    """
    if not settings.email_enabled:
        logger.info(
            EMAIL_SKIPPED,
            email=to,
            reason="email_disabled",
            subject=subject,
        )
        return

    send = ProviderRegistry[settings.email_provider]
    try:
        send(
            to=to,
            subject=subject,
            html=html,
            attachment_filename=attachment_filename,
            attachment_bytes=attachment_bytes,
            attachment_mime=attachment_mime,
        )
    except _SEND_ERRORS:
        logger.error(
            EMAIL_SEND_FAILED,
            exc_info=True,
            email=to,
            provider=settings.email_provider,
            subject=subject,
        )
        return

    logger.info(
        EMAIL_SENT,
        email=to,
        provider=settings.email_provider,
        subject=subject,
    )


def send_welcome_email(to: str) -> str:
    """Render the welcome message and send it with send_mail.

    Returns:
        The subject, even when sending is skipped or the transport fails.
    """
    subject = "Welcome to Taskman"
    html = _env.get_template("welcome.html").render()
    send_mail(to=to, subject=subject, html=html)
    return subject


def send_tasks_export_email(*, to: str, workspace_id: str, csv_text: str) -> str:
    """Render the export message with a CSV attachment and send it with send_mail.

    Returns:
        The subject, even when sending is skipped or the transport fails.
    """
    subject = f"Taskman export [{workspace_id}]"
    html = _env.get_template("tasks_export.html").render(workspace_id=workspace_id)
    send_mail(
        to=to,
        subject=subject,
        html=html,
        attachment_filename=f"tasks-{workspace_id}.csv",
        attachment_bytes=csv_text.encode("utf-8"),
        attachment_mime="text/csv",
    )
    return subject


def send_registration_otp_email(to: str, otp: str) -> str:
    """Render the registration OTP message and send it with send_mail.

    Returns:
        The subject, even when sending is skipped or the transport fails.
    """
    subject = "Your Taskman verification code"
    expires_in_minutes = max(1, settings.registration_otp_ttl_seconds // 60)
    html = _env.get_template("registration_otp.html").render(
        otp=otp,
        expires_in_minutes=expires_in_minutes,
    )
    send_mail(to=to, subject=subject, html=html)
    return subject
