from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CompanyBase(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    address: str | None = None
    tax_id: str | None = None
    state: str | None = None
    state_code: str | None = Field(default=None, min_length=2, max_length=2)
    phone: str | None = None
    email: str | None = None
    fy_start: date
    fy_end: date

    @model_validator(mode="after")
    def validate_financial_year(self) -> "CompanyBase":
        if self.fy_start >= self.fy_end:
            raise ValueError("fy_start must be before fy_end")
        return self


class CompanyCreate(CompanyBase):
    pass


class CompanyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    address: str | None = None
    tax_id: str | None = None
    state: str | None = None
    state_code: str | None = Field(default=None, min_length=2, max_length=2)
    phone: str | None = None
    email: str | None = None
    fy_start: date | None = None
    fy_end: date | None = None

    @model_validator(mode="after")
    def validate_financial_year(self) -> "CompanyUpdate":
        if self.fy_start is not None and self.fy_end is not None:
            if self.fy_start >= self.fy_end:
                raise ValueError("fy_start must be before fy_end")
        return self


class CompanyResponse(CompanyBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    is_active: bool
