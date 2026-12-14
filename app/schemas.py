"""Shared API response envelopes."""

from enum import StrEnum

from pydantic import BaseModel


class OperationStatus(StrEnum):
    """Workflow status for OperationResponse.

    Attributes:
        PENDING: Waiting on user or external action (e.g. email verification).
        QUEUED: Background work started; response includes a job id to track.
        ACCEPTED: Background work started; no job id to track.
        COMPLETED: Finished in this request (e.g. register verify).
    """

    PENDING = "pending"
    QUEUED = "queued"
    ACCEPTED = "accepted"
    COMPLETED = "completed"


class OperationResponse[T](BaseModel):
    status: OperationStatus
    message: str
    data: T | None = None
