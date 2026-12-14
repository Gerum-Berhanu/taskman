"""Registration OTP generate, hash, and verify."""

import hashlib
import hmac
import secrets

from app.core.config import settings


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
