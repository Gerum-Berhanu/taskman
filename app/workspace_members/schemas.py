from enum import StrEnum

from pydantic import UUID4, BaseModel, EmailStr

from app.core.timeutils import UtcDatetime


class WorkspaceMemberRole(StrEnum):
    OWNER = "owner"
    EDITOR = "editor"
    VIEWER = "viewer"


class WorkspaceMemberCreate(BaseModel):
    user_id: UUID4
    role: WorkspaceMemberRole


class WorkspaceMemberRead(BaseModel):
    user_id: UUID4
    role: WorkspaceMemberRole
    workspace_id: UUID4
    joined_at: UtcDatetime


class MemberInfoRead(BaseModel):
    user_id: UUID4
    email: EmailStr
    role: WorkspaceMemberRole
    joined_at: UtcDatetime
