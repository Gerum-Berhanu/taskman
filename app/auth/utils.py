"""Refresh token helpers."""

import hashlib
import secrets


def generate_refresh_token() -> str:
    """Create a URL-safe opaque refresh token."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    """Return a deterministic SHA-256 refresh-token digest."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
