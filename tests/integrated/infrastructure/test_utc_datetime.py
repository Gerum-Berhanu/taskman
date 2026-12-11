"""UtcDatetime: reject naive wire values; normalize offsets to UTC."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import TypeAdapter, ValidationError

from app.core.timeutils import UtcDatetime
from app.tasks.schemas import TaskCreate


_adapter = TypeAdapter(UtcDatetime)


def test_rejects_naive_datetime() -> None:
    with pytest.raises(ValidationError):
        _adapter.validate_python(datetime(2026, 1, 1, 12, 0, 0))


def test_rejects_naive_iso_string() -> None:
    with pytest.raises(ValidationError):
        _adapter.validate_python("2026-01-01T12:00:00")


def test_accepts_z_as_utc() -> None:
    value = _adapter.validate_python("2026-01-01T12:00:00Z")
    assert value == datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    assert value.utcoffset() == timedelta(0)


def test_normalizes_offset_to_utc() -> None:
    value = _adapter.validate_python("2026-01-01T14:00:00+02:00")
    assert value == datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    assert value.utcoffset() == timedelta(0)


def test_task_create_due_date_rejects_naive() -> None:
    with pytest.raises(ValidationError):
        TaskCreate.model_validate(
            {"title": "Naive", "due_date": "2026-06-01T15:00:00"}
        )


def test_task_create_due_date_normalizes_offset() -> None:
    task = TaskCreate.model_validate(
        {"title": "Timed", "due_date": "2026-06-01T15:00:00+03:00"}
    )
    assert task.due_date == datetime(
        2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc
    )
