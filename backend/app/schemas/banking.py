from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class StatementImportResponse(BaseModel):
    imported_count: int
    skipped_duplicate_count: int
    statement_lines: list[dict]


class MatchRequest(BaseModel):
    voucher_entry_id: UUID
    cleared_date: date | None = None


class StatementLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    txn_date: date
    description: str
    reference_no: str | None
    withdrawal_amount: Decimal
    deposit_amount: Decimal
    running_balance: Decimal | None
    status: str
    matched_voucher_entry_id: UUID | None
    cleared_date: date | None


class BrsSummaryResponse(BaseModel):
    bank_ledger_id: UUID
    as_of_date: date
    balance_as_per_books: Decimal
    unpresented_payments: Decimal
    uncleared_deposits: Decimal
    reconciled_bank_balance: Decimal
    latest_statement_balance: Decimal | None
    unreconciled_difference: Decimal | None


class ChequeCreate(BaseModel):
    bank_ledger_id: UUID
    party_ledger_id: UUID | None = None
    voucher_id: UUID | None = None
    cheque_number: str
    cheque_date: date
    amount: Decimal
    cheque_type: str
    notes: str | None = None


class ChequeStatusUpdate(BaseModel):
    status: str
    event_date: date | None = None
    bounce_reason: str | None = None
    voucher_id: UUID | None = None
    notes: str | None = None


class ChequeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    bank_ledger_id: UUID
    party_ledger_id: UUID | None
    voucher_id: UUID | None
    cheque_number: str
    cheque_date: date
    amount: Decimal
    cheque_type: str
    status: str
    deposited_date: date | None
    cleared_date: date | None
    bounced_date: date | None
    bounce_reason: str | None
    notes: str | None
