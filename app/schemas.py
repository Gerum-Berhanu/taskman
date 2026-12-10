
from enum import StrEnum

from pydantic import BaseModel


class OperationStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    ACCEPTED = "accepted"
    COMPLETED = "completed"


class OperationResponse[T](BaseModel):
    status: OperationStatus
    message: str
    data: T | None = None
    