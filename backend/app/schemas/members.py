from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr

from app.models.membership import CompanyRole, MembershipStatus


class MembershipInvite(BaseModel):
    email: EmailStr
    role: CompanyRole


class MembershipRoleUpdate(BaseModel):
    role: CompanyRole


class MembershipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    user_id: UUID | None
    invited_email: str
    role: CompanyRole
    status: MembershipStatus
    invited_by: UUID
    created_at: datetime
    updated_at: datetime


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    user_id: UUID
    action: str
    entity_type: str
    entity_id: UUID
    details: dict | None
    created_at: datetime
    updated_at: datetime
