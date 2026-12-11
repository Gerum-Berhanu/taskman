"""Password and registration OTP helpers."""

import hashlib
import hmac
import secrets

from pwdlib import PasswordHash

from app.core.config import settings


password_hash = PasswordHash.recommended()


def get_password_hash(password: str) -> str:
    """Hash a plaintext password for storage."""
    return password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Return whether a plaintext password matches the stored hash."""
    return password_hash.verify(plain_password, hashed_password)


def generate_registration_otp(
    length: int = settings.registration_otp_length,
) -> str:
    """Create a numeric registration OTP."""
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def hash_registration_otp(otp: str) -> str:
    """Return the SHA-256 digest of an OTP."""
    return hashlib.sha256(otp.encode("utf-8")).hexdigest()


def verify_registration_otp(plain: str, otp_hash: str) -> bool:
    """Return whether an OTP matches its stored digest."""
    return hmac.compare_digest(hash_registration_otp(plain), otp_hash)


def is_email_domain_allowed(email: str) -> bool:
    """Return True when the email domain is allowed (or allowlist is empty)."""
    allowed = settings.allowed_email_domains
    if not allowed:
        return True
    return email.rsplit("@", 1)[-1].casefold() in allowed
