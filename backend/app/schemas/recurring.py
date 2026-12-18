from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models.recurring import RecurringFrequency, RecurringStatus
from app.models.voucher import VoucherType
from app.schemas.vouchers import VoucherEntryInput


RecurringVoucherType = Annotated[
    VoucherType,
    Field(
        description="Recurring templates support PAYMENT, RECEIPT, CONTRA, and JOURNAL"
    ),
]
TemplateName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]


class RecurringVoucherPayload(BaseModel):
    voucher_type: RecurringVoucherType
    narration: str | None = None
    entries: Annotated[list[VoucherEntryInput], Field(min_length=2)]

    @model_validator(mode="after")
    def supported_type(self) -> "RecurringVoucherPayload":
        if self.voucher_type not in {
            VoucherType.PAYMENT,
            VoucherType.RECEIPT,
            VoucherType.CONTRA,
            VoucherType.JOURNAL,
        }:
            raise ValueError(
                "Recurring templates support PAYMENT, RECEIPT, CONTRA, or JOURNAL"
            )
        return self


class RecurringTemplateCreate(BaseModel):
    name: TemplateName
    frequency: RecurringFrequency
    start_date: date
    end_date: date | None = None
    payload: RecurringVoucherPayload

    @model_validator(mode="after")
    def end_not_before_start(self) -> "RecurringTemplateCreate":
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("end_date cannot be before start_date")
        return self


class RecurringTemplateUpdate(BaseModel):
    name: TemplateName | None = None
    frequency: RecurringFrequency | None = None
    end_date: date | None = None
    status: RecurringStatus | None = None
    payload: RecurringVoucherPayload | None = None

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> "RecurringTemplateUpdate":
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null")
        if "frequency" in self.model_fields_set and self.frequency is None:
            raise ValueError("frequency cannot be null")
        return self


class RecurringTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    name: str
    voucher_type: VoucherType
    frequency: RecurringFrequency
    start_date: date
    next_run_date: date
    end_date: date | None
    last_run_date: date | None
    last_voucher_id: UUID | None
    status: RecurringStatus
    payload: dict[str, Any]
    created_by: UUID
    created_at: datetime
    updated_at: datetime


class RecurringRunResponse(BaseModel):
    template: RecurringTemplateResponse
    voucher_id: UUID


class RecurringBatchRunResponse(BaseModel):
    results: list[RecurringRunResponse]
