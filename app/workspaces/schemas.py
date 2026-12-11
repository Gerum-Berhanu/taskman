from pydantic import UUID4, BaseModel, Field

from app.core.timeutils import UtcDatetime


class WorkspaceBase(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class WorkspaceCreate(WorkspaceBase):
    pass


class WorkspaceRead(WorkspaceBase):
    id: UUID4
    created_at: UtcDatetime
