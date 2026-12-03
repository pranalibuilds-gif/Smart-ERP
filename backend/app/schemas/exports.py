from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr


class InvoiceEmailRequest(BaseModel):
    recipient_email: EmailStr


class InvoiceEmailResponse(BaseModel):
    status: Literal["queued_disabled", "queued_mock"]
    voucher_id: UUID
    voucher_number: str
    recipient_email: EmailStr
    detail: str
