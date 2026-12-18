from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr


class InvoiceEmailRequest(BaseModel):
    recipient_email: EmailStr


class InvoiceEmailResponse(BaseModel):
    status: Literal["queued"]
    voucher_id: UUID
    voucher_number: str
    recipient_email: EmailStr
    detail: str


class EmailOutboxResponse(BaseModel):
    id: UUID
    to_email: EmailStr
    subject: str
    attachment_type: str | None
    attachment_entity_id: UUID | None
    status: str
    attempts: int
    max_attempts: int
    last_error: str | None
    sent_at: datetime | None
    created_at: datetime
