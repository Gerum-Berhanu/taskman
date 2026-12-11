"""TaskUpdate: omit vs null for required vs nullable columns."""

import pytest
from pydantic import ValidationError

from app.tasks.schemas import TaskStatus, TaskUpdate


def test_omit_leaves_required_fields_unset() -> None:
    update = TaskUpdate.model_validate({"description": "only this"})
    assert update.model_dump(exclude_unset=True) == {"description": "only this"}


def test_null_title_rejected() -> None:
    with pytest.raises(ValidationError):
        TaskUpdate.model_validate({"title": None})


def test_null_status_rejected() -> None:
    with pytest.raises(ValidationError):
        TaskUpdate.model_validate({"status": None})


def test_null_clears_nullable_fields() -> None:
    update = TaskUpdate.model_validate(
        {
            "description": None,
            "due_date": None,
            "assigned_user_id": None,
        }
    )
    assert update.model_dump(exclude_unset=True) == {
        "description": None,
        "due_date": None,
        "assigned_user_id": None,
    }


def test_set_title_and_status() -> None:
    update = TaskUpdate.model_validate(
        {"title": "Renamed", "status": "completed"}
    )
    assert update.model_dump(exclude_unset=True) == {
        "title": "Renamed",
        "status": TaskStatus.completed,
    }
