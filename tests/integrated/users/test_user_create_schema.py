"""UserCreate OpenAPI advertises signup email domain allowlist."""

from app.core.config import settings
from app.users.schemas import UserCreate, UserBase


def test_user_create_email_schema_unrestricted_when_allowlist_empty(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "allowed_email_domains", frozenset())
    email_schema = UserCreate.model_json_schema()["properties"]["email"]
    assert "allowlist" in email_schema["description"].casefold()
    assert "unrestricted" in email_schema["description"].casefold()
    assert "Allowed:" not in email_schema["description"]


def test_user_create_email_schema_lists_configured_domains(monkeypatch) -> None:
    monkeypatch.setattr(
        settings,
        "allowed_email_domains",
        frozenset({"gmail.com", "example.com"}),
    )
    email_schema = UserCreate.model_json_schema()["properties"]["email"]
    assert "Allowed: example.com, gmail.com" in email_schema["description"]


def test_user_base_email_has_no_allowlist_description() -> None:
    email_schema = UserBase.model_json_schema()["properties"]["email"]
    assert "description" not in email_schema or "allowlist" not in (
        email_schema.get("description") or ""
    ).casefold()
