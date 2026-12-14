"""Signup email domain allowlist checks."""

from app.core.config import settings


def is_email_domain_allowed(email: str) -> bool:
    """Return True when the email domain is allowed (or allowlist is empty)."""
    allowed = settings.allowed_email_domains
    if not allowed:
        return True
    return email.rsplit("@", 1)[-1].casefold() in allowed
