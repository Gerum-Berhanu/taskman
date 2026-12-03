"""Refresh-token helpers."""

import hashlib
import secrets

def generate_refresh_token() -> str:
    """Create a URL-safe opaque refresh token for the client."""
    # ~32 bytes -> url-safe string; fine to send to clients
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    """SHA-256 digest of a refresh token for safe DB lookup.

    Why SHA-256 here:
    - Deterministic: same input -> same hash -> exact DB lookup / unique index
    - Fast: refresh happens often; argon2/bcrypt would be needlessly slow
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()