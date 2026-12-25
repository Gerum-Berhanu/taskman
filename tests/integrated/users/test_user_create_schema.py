"""UserCreate OpenAPI and validation for signup email domain allowlist."""

import pytest
from pydantic import ValidationError

from app.core.config import settings
from app.users.exceptions import InvalidEmailDomainError
from app.users.schemas import UserBase, UserCreate
from app.users.service import _assert_email_domain_allowed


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
    assert (
        "description" not in email_schema
        or "allowlist" not in (email_schema.get("description") or "").casefold()
    )


def test_user_create_rejects_domain_outside_allowlist(monkeypatch) -> None:
    monkeypatch.setattr(settings, "allowed_email_domains", frozenset({"gmail.com"}))
    with pytest.raises(ValidationError) as exc_info:
        UserCreate.model_validate(
            {"email": "user@yahoo.com", "password": "password123"}
        )
    assert "Email domain is not allowed" in str(exc_info.value)


def test_user_create_allows_domain_on_allowlist(monkeypatch) -> None:
    monkeypatch.setattr(settings, "allowed_email_domains", frozenset({"gmail.com"}))
    user = UserCreate.model_validate(
        {"email": "user@gmail.com", "password": "password123"}
    )
    assert user.email == "user@gmail.com"


def test_service_assert_still_rejects_disallowed_domain(monkeypatch) -> None:
    monkeypatch.setattr(settings, "allowed_email_domains", frozenset({"gmail.com"}))
    with pytest.raises(InvalidEmailDomainError):
        _assert_email_domain_allowed("user@yahoo.com")
