"""User registration email jobs."""

from app.infrastructure.email.mails import (
    send_registration_otp_email,
    send_welcome_email,
)
from app.infrastructure.messaging.celery_app import celery_app


@celery_app.task(name="taskman.send_registration_otp_email_task")
def send_registration_otp_email_task(email: str, otp: str) -> None:
    send_registration_otp_email(email, otp)


@celery_app.task(name="taskman.send_welcome_email_task")
def send_welcome_email_task(email: str) -> None:
    send_welcome_email(email)
