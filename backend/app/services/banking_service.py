import csv
import hashlib
import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
)
from app.models.accounting import AccountGroup, Ledger
from app.models.banking import BankStatementLine, StatementLineStatus
from app.models.banking import ChequeRecord, ChequeStatus, ChequeType
from app.models.company import Company
from app.models.voucher import Voucher, VoucherEntry
from app.schemas.banking import BrsSummaryResponse, StatementImportResponse


ZERO = Decimal("0")
FOUR = Decimal("0.0001")


def _bank_ledger(db: Session, company: Company, bank_ledger_id: UUID) -> Ledger:
    row = db.execute(
        select(Ledger, AccountGroup.name)
        .join(AccountGroup, AccountGroup.id == Ledger.group_id)
        .where(
            Ledger.id == bank_ledger_id,
            Ledger.company_id == company.id,
            Ledger.is_active.is_(True),
        )
    ).first()
    if row is None:
        raise NotFoundError("Bank ledger not found")
    ledger, group_name = row
    if group_name != "Bank Accounts":
        raise BusinessRuleError("Ledger must belong to Bank Accounts")
    return ledger


def _decimal(value: str | None) -> Decimal:
    cleaned = (value or "0").replace(",", "").strip()
    try:
        amount = Decimal(cleaned or "0")
    except InvalidOperation as exc:
        raise BusinessRuleError(f"Invalid decimal amount: {value}") from exc
    if amount < 0:
        raise BusinessRuleError("Statement amounts cannot be negative")
    return amount.quantize(FOUR)


def _fingerprint(
    company_id: UUID,
    bank_ledger_id: UUID,
    txn_date: date,
    amount: Decimal,
    direction: str,
    reference_no: str | None,
    description: str,
) -> str:
    ref = (reference_no or "").strip().upper()
    normalized_description = re.sub(r"\s+", " ", description.strip().upper())
    raw = "|".join(
        [
            str(company_id),
            str(bank_ledger_id),
            txn_date.isoformat(),
            str(amount),
            direction,
            ref,
            normalized_description,
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def import_csv_statement(
    db: Session,
    *,
    company: Company,
    user_id: UUID,
    bank_ledger_id: UUID,
    csv_bytes: bytes,
) -> StatementImportResponse:
    _bank_ledger(db, company, bank_ledger_id)
    try:
        text = csv_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BusinessRuleError("CSV must be UTF-8 encoded") from exc
    reader = csv.DictReader(io.StringIO(text))
    required = {"date", "description", "reference_no", "withdrawal", "deposit", "balance"}
    if reader.fieldnames is None or not required.issubset(set(reader.fieldnames)):
        raise BusinessRuleError(
            "CSV headers must include date, description, reference_no, withdrawal, deposit, balance"
        )

    imported = []
    skipped = 0
    for row in reader:
        try:
            txn_date = date.fromisoformat((row["date"] or "").strip())
        except ValueError as exc:
            raise BusinessRuleError(f"Invalid statement date: {row['date']}") from exc
        withdrawal = _decimal(row.get("withdrawal"))
        deposit = _decimal(row.get("deposit"))
        if (withdrawal > ZERO) == (deposit > ZERO):
            raise BusinessRuleError("Exactly one of withdrawal or deposit must be positive")
        balance = _decimal(row.get("balance"))
        reference_no = (row.get("reference_no") or "").strip() or None
        description = (row.get("description") or "").strip()
        direction = "WITHDRAWAL" if withdrawal > ZERO else "DEPOSIT"
        amount = withdrawal if withdrawal > ZERO else deposit
        fingerprint = _fingerprint(
            company.id,
            bank_ledger_id,
            txn_date,
            amount,
            direction,
            reference_no,
            description,
        )
        existing = db.scalar(
            select(BankStatementLine.id).where(
                BankStatementLine.company_id == company.id,
                BankStatementLine.bank_ledger_id == bank_ledger_id,
                BankStatementLine.fingerprint == fingerprint,
            )
        )
        if existing is not None:
            skipped += 1
            continue
        line = BankStatementLine(
            company_id=company.id,
            bank_ledger_id=bank_ledger_id,
            txn_date=txn_date,
            description=description,
            reference_no=reference_no,
            withdrawal_amount=withdrawal,
            deposit_amount=deposit,
            running_balance=balance,
            fingerprint=fingerprint,
            status=StatementLineStatus.UNMATCHED,
            imported_by=user_id,
        )
        db.add(line)
        db.flush()
        imported.append(line)
    db.commit()
    for line in imported:
        db.refresh(line)
    return StatementImportResponse(
        imported_count=len(imported),
        skipped_duplicate_count=skipped,
        statement_lines=[{"id": line.id, "txn_date": line.txn_date} for line in imported],
    )


def match_statement_line(
    db: Session,
    *,
    company: Company,
    line_id: UUID,
    voucher_entry_id: UUID,
    cleared_date: date | None,
) -> BankStatementLine:
    line = db.scalar(
        select(BankStatementLine).where(
            BankStatementLine.id == line_id,
            BankStatementLine.company_id == company.id,
        )
    )
    if line is None:
        raise NotFoundError("Statement line not found")
    if line.status == StatementLineStatus.MATCHED:
        raise ConflictError("Statement line is already matched")
    entry = db.scalar(
        select(VoucherEntry).join(Voucher, Voucher.id == VoucherEntry.voucher_id).where(
            VoucherEntry.id == voucher_entry_id,
            Voucher.company_id == company.id,
            VoucherEntry.ledger_id == line.bank_ledger_id,
        )
    )
    if entry is None:
        raise BusinessRuleError("Voucher entry does not belong to the statement bank ledger")
    existing = db.scalar(
        select(BankStatementLine.id).where(
            BankStatementLine.matched_voucher_entry_id == voucher_entry_id,
            BankStatementLine.company_id == company.id,
        )
    )
    if existing is not None:
        raise ConflictError("Voucher entry is already matched")

    statement_amount = (
        line.deposit_amount if line.deposit_amount > ZERO else line.withdrawal_amount
    )
    if line.deposit_amount > ZERO:
        if entry.debit_amount <= ZERO or entry.debit_amount != statement_amount:
            raise BusinessRuleError("Statement deposit does not match book debit amount")
    else:
        if entry.credit_amount <= ZERO or entry.credit_amount != statement_amount:
            raise BusinessRuleError("Statement withdrawal does not match book credit amount")
    line.status = StatementLineStatus.MATCHED
    line.matched_voucher_entry_id = voucher_entry_id
    line.cleared_date = cleared_date or line.txn_date
    db.commit()
    db.refresh(line)
    return line


def unmatch_statement_line(db: Session, company: Company, line_id: UUID) -> BankStatementLine:
    line = db.scalar(
        select(BankStatementLine).where(
            BankStatementLine.id == line_id,
            BankStatementLine.company_id == company.id,
        )
    )
    if line is None:
        raise NotFoundError("Statement line not found")
    line.status = StatementLineStatus.UNMATCHED
    line.matched_voucher_entry_id = None
    line.cleared_date = None
    db.commit()
    db.refresh(line)
    return line


def ignore_statement_line(db: Session, company: Company, line_id: UUID) -> BankStatementLine:
    line = db.scalar(
        select(BankStatementLine).where(
            BankStatementLine.id == line_id,
            BankStatementLine.company_id == company.id,
        )
    )
    if line is None:
        raise NotFoundError("Statement line not found")
    line.status = StatementLineStatus.IGNORED
    line.matched_voucher_entry_id = None
    line.cleared_date = None
    db.commit()
    db.refresh(line)
    return line


def get_brs_summary(
    db: Session,
    company: Company,
    bank_ledger_id: UUID,
    as_of_date: date,
) -> BrsSummaryResponse:
    _bank_ledger(db, company, bank_ledger_id)
    entries = db.execute(
        select(VoucherEntry)
        .join(Voucher, Voucher.id == VoucherEntry.voucher_id)
        .where(
            Voucher.company_id == company.id,
            VoucherEntry.ledger_id == bank_ledger_id,
            Voucher.voucher_date <= as_of_date,
        )
    ).scalars()
    book_entries = list(entries)
    opening = ZERO
    ledger = db.get(Ledger, bank_ledger_id)
    if ledger:
        opening = ledger.opening_balance
    balance_books = opening + sum((e.debit_amount for e in book_entries), ZERO) - sum(
        (e.credit_amount for e in book_entries), ZERO
    )

    matched_ids = set(
        db.scalars(
            select(BankStatementLine.matched_voucher_entry_id).where(
                BankStatementLine.company_id == company.id,
                BankStatementLine.bank_ledger_id == bank_ledger_id,
                BankStatementLine.status == StatementLineStatus.MATCHED,
            )
        )
    )
    unpresented = sum(
        (e.credit_amount for e in book_entries if e.id not in matched_ids),
        ZERO,
    )
    uncleared = sum(
        (e.debit_amount for e in book_entries if e.id not in matched_ids),
        ZERO,
    )
    reconciled = balance_books + unpresented - uncleared
    latest = db.scalar(
        select(BankStatementLine.running_balance)
        .where(
            BankStatementLine.company_id == company.id,
            BankStatementLine.bank_ledger_id == bank_ledger_id,
            BankStatementLine.txn_date <= as_of_date,
        )
        .order_by(BankStatementLine.txn_date.desc(), BankStatementLine.created_at.desc())
    )
    difference = reconciled - latest if latest is not None else None
    return BrsSummaryResponse(
        bank_ledger_id=bank_ledger_id,
        as_of_date=as_of_date,
        balance_as_per_books=balance_books,
        unpresented_payments=unpresented,
        uncleared_deposits=uncleared,
        reconciled_bank_balance=reconciled,
        latest_statement_balance=latest,
        unreconciled_difference=difference,
    )


ALLOWED_CHEQUE_TRANSITIONS = {
    ChequeStatus.PENDING: {ChequeStatus.DEPOSITED, ChequeStatus.CLEARED, ChequeStatus.CANCELLED},
    ChequeStatus.DEPOSITED: {ChequeStatus.CLEARED, ChequeStatus.BOUNCED, ChequeStatus.CANCELLED},
    ChequeStatus.BOUNCED: {ChequeStatus.CANCELLED},
    ChequeStatus.CLEARED: set(),
    ChequeStatus.CANCELLED: set(),
}


def _owned_ledger(db: Session, company: Company, ledger_id: UUID) -> Ledger:
    row = db.execute(
        select(Ledger, AccountGroup.name)
        .join(AccountGroup, AccountGroup.id == Ledger.group_id)
        .where(Ledger.id == ledger_id, Ledger.company_id == company.id)
    ).first()
    if row is None:
        raise NotFoundError("Ledger not found")
    return row[0]


def create_cheque(
    db: Session,
    *,
    company: Company,
    user_id: UUID,
    payload,
) -> ChequeRecord:
    bank = _bank_ledger(db, company, payload.bank_ledger_id)
    if payload.party_ledger_id:
        _owned_ledger(db, company, payload.party_ledger_id)
    if payload.voucher_id:
        from app.models.voucher import Voucher
        voucher = db.scalar(
            select(Voucher).where(Voucher.id == payload.voucher_id, Voucher.company_id == company.id)
        )
        if voucher is None:
            raise NotFoundError("Voucher not found")
    try:
        cheque_type = ChequeType(payload.cheque_type)
    except ValueError as exc:
        raise BusinessRuleError("Invalid cheque type") from exc
    cheque = ChequeRecord(
        company_id=company.id,
        bank_ledger_id=bank.id,
        party_ledger_id=payload.party_ledger_id,
        voucher_id=payload.voucher_id,
        cheque_number=payload.cheque_number.strip(),
        cheque_date=payload.cheque_date,
        amount=payload.amount,
        cheque_type=cheque_type,
        status=ChequeStatus.PENDING,
        notes=payload.notes,
        created_by=user_id,
    )
    if cheque.amount <= ZERO:
        raise BusinessRuleError("Cheque amount must be positive")
    db.add(cheque)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        if "uq_cheque_company_bank_type_number" in str(exc):
            raise ConflictError("Duplicate cheque number") from exc
        raise
    db.refresh(cheque)
    return cheque


def get_cheque(db: Session, company: Company, cheque_id: UUID) -> ChequeRecord:
    cheque = db.scalar(
        select(ChequeRecord).where(
            ChequeRecord.id == cheque_id,
            ChequeRecord.company_id == company.id,
        )
    )
    if cheque is None:
        raise NotFoundError("Cheque not found")
    return cheque


def update_cheque_status(
    db: Session,
    *,
    company: Company,
    cheque_id: UUID,
    payload,
) -> ChequeRecord:
    cheque = get_cheque(db, company, cheque_id)
    try:
        new_status = ChequeStatus(payload.status)
    except ValueError as exc:
        raise BusinessRuleError("Invalid cheque status") from exc
    if new_status not in ALLOWED_CHEQUE_TRANSITIONS.get(cheque.status, set()):
        raise BusinessRuleError(
            f"Invalid cheque transition: {cheque.status.value} -> {new_status.value}"
        )
    if new_status == ChequeStatus.BOUNCED and not (payload.bounce_reason or "").strip():
        raise BusinessRuleError("bounce_reason is required when bouncing a cheque")
    if payload.voucher_id:
        from app.models.voucher import Voucher
        voucher = db.scalar(
            select(Voucher).where(Voucher.id == payload.voucher_id, Voucher.company_id == company.id)
        )
        if voucher is None:
            raise NotFoundError("Voucher not found")
        cheque.voucher_id = payload.voucher_id
    event_date = payload.event_date
    if new_status == ChequeStatus.DEPOSITED:
        cheque.deposited_date = event_date
    elif new_status == ChequeStatus.CLEARED:
        cheque.cleared_date = event_date
    elif new_status == ChequeStatus.BOUNCED:
        cheque.bounced_date = event_date
        cheque.bounce_reason = payload.bounce_reason.strip()
    if payload.notes is not None:
        cheque.notes = payload.notes
    cheque.status = new_status
    db.commit()
    db.refresh(cheque)
    return cheque
