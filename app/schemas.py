from enum import StrEnum

from pydantic import BaseModel


class OperationStatus(StrEnum):
    """Workflow status for OperationResponse.

    pending: waiting on user or external action (e.g. email verification).
    accepted: background work started; no job id to track.
    queued: background work started; response includes a job id to track.
    completed: finished in this request (e.g. register verify).
    """

    PENDING = "pending"
    QUEUED = "queued"
    ACCEPTED = "accepted"
    COMPLETED = "completed"


class OperationResponse[T](BaseModel):
    status: OperationStatus
    message: str
    data: T | None = None
