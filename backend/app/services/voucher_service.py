from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
)
from app.models.accounting import AccountGroup, AccountNature, Ledger
from app.models.audit import AuditLog
from app.models.company import Company
from app.models.inventory import InventoryTransaction, StockDirection, StockItem
from app.models.voucher import (
    Voucher,
    VoucherEntry,
    VoucherItemLine,
    VoucherType,
)
from app.schemas.vouchers import (
    AccountingVoucherCreate,
    ItemVoucherCreate,
    NoteVoucherCreate,
    VoucherReverseRequest,
)
from app.services import inventory_service
from app.services.gst_service import determine_supply_type, ensure_gst_ledgers, split_line_tax, GST_LEDGER_NAMES
from app.models.voucher import SupplyType


FOUR_PLACES = Decimal("0.0001")
ZERO = Decimal("0")
VOUCHER_PREFIXES = {
    VoucherType.SALES: "SAL",
    VoucherType.PURCHASE: "PUR",
    VoucherType.PAYMENT: "PAY",
    VoucherType.RECEIPT: "RCT",
    VoucherType.CONTRA: "CNT",
    VoucherType.JOURNAL: "JRN",
    VoucherType.CREDIT_NOTE: "CRN",
    VoucherType.DEBIT_NOTE: "DBN",
    VoucherType.STOCK_TRANSFER: "TRF",
}


def _round_amount(value: Decimal) -> Decimal:
    return value.quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)


def _assert_balanced(entries: list[tuple[UUID, Decimal, Decimal]]) -> None:
    debit_total = sum((entry[1] for entry in entries), ZERO)
    credit_total = sum((entry[2] for entry in entries), ZERO)
    if debit_total != credit_total:
        raise BusinessRuleError(
            f"Unbalanced voucher: debits {debit_total} do not equal credits {credit_total}"
        )


def _commit_or_raise(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        constraint_name = getattr(getattr(error.orig, "diag", None), "constraint_name", "")
        if constraint_name == "uq_voucher_company_type_number":
            raise ConflictError("Voucher number already exists for this type") from error
        raise


def _locked_company(db: Session, company_id: UUID) -> Company:
    company = db.scalar(
        select(Company)
        .where(Company.id == company_id, Company.is_active.is_(True))
        .with_for_update()
    )
    if company is None:
        raise NotFoundError("Active company not found")
    return company


def _validate_voucher_date(company: Company, voucher_date: date) -> None:
    if not company.fy_start <= voucher_date <= company.fy_end:
        raise BusinessRuleError("Voucher date is outside the company's financial year")


def _next_voucher_number(
    db: Session, company_id: UUID, voucher_type: VoucherType
) -> str:
    prefix = VOUCHER_PREFIXES[voucher_type]
    numbers = db.scalars(
        select(Voucher.voucher_number).where(
            Voucher.company_id == company_id,
            Voucher.voucher_type == voucher_type,
        )
    )
    highest = 0
    expected_prefix = f"{prefix}-"
    for existing in numbers:
        if existing.startswith(expected_prefix):
            suffix = existing[len(expected_prefix) :]
            if suffix.isdigit():
                highest = max(highest, int(suffix))
    return f"{prefix}-{highest + 1:04d}"


def _active_ledgers(
    db: Session, company_id: UUID, ledger_ids: set[UUID]
) -> dict[UUID, tuple[Ledger, AccountNature, str]]:
    if not ledger_ids:
        return {}
    rows = db.execute(
        select(Ledger, AccountGroup.nature, AccountGroup.name)
        .join(AccountGroup, AccountGroup.id == Ledger.group_id)
        .where(
            Ledger.company_id == company_id,
            Ledger.id.in_(ledger_ids),
            Ledger.is_active.is_(True),
        )
    )
    result: dict[UUID, tuple[Ledger, AccountNature, str]] = {}
    for ledger, nature, group_name in rows:
        result[ledger.id] = (ledger, nature, group_name)
    missing = ledger_ids - result.keys()
    if missing:
        raise NotFoundError("One or more ledgers are inactive or do not belong to this company")
    return result


def _active_items(
    db: Session, company_id: UUID, item_ids: set[UUID]
) -> dict[UUID, StockItem]:
    items = {
        item.id: item
        for item in db.scalars(
            select(StockItem).where(
                StockItem.company_id == company_id,
                StockItem.id.in_(item_ids),
                StockItem.is_active.is_(True),
            )
        )
    } if item_ids else {}
    if item_ids - items.keys():
        raise NotFoundError("One or more stock items are inactive or do not belong to this company")
    return items


def _validate_item_account_ledger(
    ledger: tuple[Ledger, AccountNature, str],
    expected_nature: AccountNature,
    role: str,
) -> None:
    if ledger[1] != expected_nature:
        raise BusinessRuleError(f"{role} ledger must belong to an {expected_nature.value.lower()} group")


def _new_voucher(
    db: Session,
    company_id: UUID,
    user_id: UUID,
    voucher_type: VoucherType,
    voucher_date: date,
    total_amount: Decimal,
    narration: str | None,
    *,
    party_ledger_id: UUID | None = None,
    original_voucher_id: UUID | None = None,
) -> Voucher:
    voucher = Voucher(
        company_id=company_id,
        voucher_type=voucher_type,
        voucher_number=_next_voucher_number(db, company_id, voucher_type),
        voucher_date=voucher_date,
        party_ledger_id=party_ledger_id,
        narration=narration,
        total_amount=total_amount,
        original_voucher_id=original_voucher_id,
        created_by=user_id,
    )
    db.add(voucher)
    db.flush()
    return voucher


def _persist_entries(
    db: Session,
    voucher: Voucher,
    entries: list[tuple[UUID, Decimal, Decimal]],
) -> None:
    _assert_balanced(entries)
    db.add_all(
        [
            VoucherEntry(
                voucher_id=voucher.id,
                ledger_id=ledger_id,
                debit_amount=debit,
                credit_amount=credit,
            )
            for ledger_id, debit, credit in entries
        ]
    )
    db.flush()


def validate_accounting_voucher_payload(
    db: Session,
    *,
    company_id: UUID,
    payload: AccountingVoucherCreate,
) -> None:
    entry_values = [
        (
            line.ledger_id,
            _round_amount(line.debit_amount),
            _round_amount(line.credit_amount),
        )
        for line in payload.entries
    ]
    _assert_balanced(entry_values)
    ledger_ids = {line[0] for line in entry_values}
    ledgers = _active_ledgers(db, company_id, ledger_ids)

    if payload.voucher_type == VoucherType.CONTRA:
        if len(entry_values) != 2 or len(ledger_ids) != 2:
            raise BusinessRuleError("Contra voucher requires exactly two different ledgers")
        cash_bank_names = {"Cash-in-Hand", "Bank Accounts"}
        if any(ledgers[ledger_id][2] not in cash_bank_names for ledger_id in ledger_ids):
            raise BusinessRuleError("Contra vouchers can only transfer between cash or bank ledgers")
    elif payload.voucher_type == VoucherType.PAYMENT:
        payment_credits = [
            ledgers[ledger_id][2]
            for ledger_id, _debit, credit in entry_values
            if credit > 0
        ]
        if not payment_credits or any(
            name not in {"Cash-in-Hand", "Bank Accounts"}
            for name in payment_credits
        ):
            raise BusinessRuleError("Payment must credit at least one cash or bank ledger")
    elif payload.voucher_type == VoucherType.RECEIPT:
        receipt_debits = [
            ledgers[ledger_id][2]
            for ledger_id, debit, _credit in entry_values
            if debit > 0
        ]
        if not receipt_debits or any(
            name not in {"Cash-in-Hand", "Bank Accounts"}
            for name in receipt_debits
        ):
            raise BusinessRuleError("Receipt must debit at least one cash or bank ledger")


def _audit(
    db: Session,
    company_id: UUID,
    user_id: UUID,
    voucher: Voucher,
    action: str,
    details: dict,
) -> None:
    db.add(
        AuditLog(
            company_id=company_id,
            user_id=user_id,
            action=action,
            entity_type="voucher",
            entity_id=voucher.id,
            details=details,
        )
    )


def post_item_voucher(
    db: Session,
    *,
    company_id: UUID,
    user_id: UUID,
    voucher_type: VoucherType,
    payload: ItemVoucherCreate,
    commit: bool = True,
) -> dict:
    if voucher_type not in {VoucherType.SALES, VoucherType.PURCHASE}:
        raise BusinessRuleError("Item voucher type must be SALES or PURCHASE")
    try:
        company = _locked_company(db, company_id)
        _validate_voucher_date(company, payload.voucher_date)
        item_ids = {line.item_id for line in payload.items}
        items = _active_items(db, company_id, item_ids)

        ledger_ids = {
            payload.party_ledger_id,
            payload.account_ledger_id,
        }
        if payload.tax_ledger_id is not None:
            ledger_ids.add(payload.tax_ledger_id)
        ledgers = _active_ledgers(db, company_id, ledger_ids)
        account_nature = (
            AccountNature.INCOME
            if voucher_type == VoucherType.SALES
            else AccountNature.EXPENSE
        )
        _validate_item_account_ledger(
            ledgers[payload.account_ledger_id], account_nature, "Account"
        )
        if payload.party_ledger_id == payload.account_ledger_id:
            raise BusinessRuleError("Party and account ledgers must be different")

        prepared_lines: list[dict] = []
        taxable_total = ZERO
        tax_total = ZERO
        gst_splits: list[dict] = []
        party = ledgers[payload.party_ledger_id][0]
        supply_type = determine_supply_type(company, party)
        gst_ledgers: dict = {}
        if payload.tax_ledger_id is None:
            gst_ledgers = ensure_gst_ledgers(db, company_id)
        for input_line in payload.items:
            item = items[input_line.item_id]
            warehouse_id = inventory_service.resolve_warehouse_id(
                db, company_id, input_line.warehouse_id
            )
            tax_percent = (
                item.tax_percent
                if input_line.tax_percent is None
                else input_line.tax_percent
            )
            taxable = _round_amount(input_line.quantity * input_line.rate)
            if payload.tax_ledger_id is None and tax_percent > 0:
                if supply_type == SupplyType.NONE:
                    raise BusinessRuleError(
                        "Company and party GST state codes are required for automatic GST"
                    )
                split = split_line_tax(taxable, tax_percent, supply_type)
                tax = split["cgst"] + split["sgst"] + split["igst"]
            else:
                tax = _round_amount(taxable * tax_percent / Decimal("100"))
                split = {"cgst": ZERO, "sgst": ZERO, "igst": ZERO}
            line_total = taxable + tax
            gst_splits.append(split)
            prepared_lines.append(
                {
                    "item_id": item.id,
                    "warehouse_id": warehouse_id,
                    "quantity": input_line.quantity,
                    "rate": input_line.rate,
                    "tax_percent": tax_percent,
                    "tax_amount": tax,
                    "taxable_amount": taxable,
                    "line_total": line_total,
                    "supply_type": supply_type,
                    "split": split,
                }
            )
            taxable_total += taxable
            tax_total += tax

        if tax_total > 0 and payload.tax_ledger_id is None:
            if supply_type == SupplyType.NONE:
                raise BusinessRuleError(
                    "Company and party GST state codes are required for automatic GST"
                )
        if payload.tax_ledger_id is not None and payload.tax_ledger_id in {
            payload.party_ledger_id,
            payload.account_ledger_id,
        }:
            raise BusinessRuleError("Tax ledger must be different from party and account ledgers")
        gross_total = taxable_total + tax_total
        voucher = _new_voucher(
            db,
            company_id,
            user_id,
            voucher_type,
            payload.voucher_date,
            gross_total,
            payload.narration,
            party_ledger_id=payload.party_ledger_id,
        )

        entries: list[tuple[UUID, Decimal, Decimal]]
        if voucher_type == VoucherType.SALES:
            entries = [
                (payload.party_ledger_id, gross_total, ZERO),
                (payload.account_ledger_id, ZERO, taxable_total),
            ]
            if tax_total > 0:
                if payload.tax_ledger_id is not None:
                    entries.append((payload.tax_ledger_id, ZERO, tax_total))
                else:
                    names = (
                        ("Output CGST", "cgst"),
                        ("Output SGST", "sgst"),
                        ("Output IGST", "igst"),
                    )
                    for ledger_name, split_key in names:
                        amount = sum(
                            (split[split_key] for split in gst_splits), ZERO
                        )
                        if amount:
                            entries.append((gst_ledgers[ledger_name].id, ZERO, amount))
        else:
            entries = [
                (payload.account_ledger_id, taxable_total, ZERO),
                (payload.party_ledger_id, ZERO, gross_total),
            ]
            if tax_total > 0:
                if payload.tax_ledger_id is not None:
                    entries.append((payload.tax_ledger_id, tax_total, ZERO))
                else:
                    names = (
                        ("Input CGST", "cgst"),
                        ("Input SGST", "sgst"),
                        ("Input IGST", "igst"),
                    )
                    for ledger_name, split_key in names:
                        amount = sum(
                            (split[split_key] for split in gst_splits), ZERO
                        )
                        if amount:
                            entries.append((gst_ledgers[ledger_name].id, amount, ZERO))

        for line in prepared_lines:
            split = line["split"]
            intra = line["supply_type"] == SupplyType.INTRA_STATE
            inter = line["supply_type"] == SupplyType.INTER_STATE
            item_line = VoucherItemLine(
                voucher_id=voucher.id,
                item_id=line["item_id"],
                warehouse_id=line["warehouse_id"],
                quantity=line["quantity"],
                rate=line["rate"],
                tax_percent=line["tax_percent"],
                tax_amount=line["tax_amount"],
                line_total=line["line_total"],
                taxable_amount=line["taxable_amount"],
                supply_type=line["supply_type"],
                cgst_rate=line["tax_percent"] / 2 if intra else ZERO,
                cgst_amount=split["cgst"],
                sgst_rate=line["tax_percent"] / 2 if intra else ZERO,
                sgst_amount=split["sgst"],
                igst_rate=line["tax_percent"] if inter else ZERO,
                igst_amount=split["igst"],
            )
            db.add(item_line)
            db.flush()
            if voucher_type == VoucherType.SALES:
                inventory_service.record_stock_out(
                    db,
                    company_id=company_id,
                    voucher_id=voucher.id,
                    item_id=line["item_id"],
                    warehouse_id=line["warehouse_id"],
                    movement_date=payload.voucher_date,
                    quantity=line["quantity"],
                    selling_or_movement_rate=line["rate"],
                    voucher_item_line_id=item_line.id,
                )
            else:
                inventory_service.record_stock_in(
                    db,
                    company_id=company_id,
                    voucher_id=voucher.id,
                    item_id=line["item_id"],
                    warehouse_id=line["warehouse_id"],
                    received_date=payload.voucher_date,
                    quantity=line["quantity"],
                    unit_cost=line["rate"],
                    voucher_item_line_id=item_line.id,
                )

        _persist_entries(db, voucher, entries)
        _audit(
            db,
            company_id,
            user_id,
            voucher,
            "voucher.posted",
            {"voucher_type": voucher_type.value, "voucher_number": voucher.voucher_number},
        )
        if commit:
            _commit_or_raise(db)
        return get_voucher(db, company_id, voucher.id)
    except Exception:
        db.rollback()
        raise


def _find_original_note_ledgers(
    db: Session,
    company_id: UUID,
    original: Voucher,
    note_type: VoucherType,
) -> tuple[UUID, UUID | None]:
    original_account_nature = (
        AccountNature.INCOME
        if note_type == VoucherType.CREDIT_NOTE
        else AccountNature.EXPENSE
    )
    original_side = (
        VoucherEntry.credit_amount
        if note_type == VoucherType.CREDIT_NOTE
        else VoucherEntry.debit_amount
    )
    account_candidates = db.scalars(
        select(VoucherEntry.ledger_id)
        .join(Ledger, Ledger.id == VoucherEntry.ledger_id)
        .join(AccountGroup, AccountGroup.id == Ledger.group_id)
        .where(
            VoucherEntry.voucher_id == original.id,
            VoucherEntry.ledger_id != original.party_ledger_id,
            original_side > 0,
            AccountGroup.nature == original_account_nature,
        )
        .distinct()
    ).all()
    if len(account_candidates) != 1:
        raise BusinessRuleError("Could not identify the original sales or purchase ledger")
    account_ledger_id = account_candidates[0]

    tax_candidates = db.scalars(
        select(VoucherEntry.ledger_id)
        .where(
            VoucherEntry.voucher_id == original.id,
            VoucherEntry.ledger_id != original.party_ledger_id,
            VoucherEntry.ledger_id != account_ledger_id,
            original_side > 0,
        )
        .distinct()
    ).all()
    if len(tax_candidates) > 1:
        tax_names = set(
            db.scalars(select(Ledger.name).where(Ledger.id.in_(tax_candidates)))
        )
        if tax_names.issubset(set(GST_LEDGER_NAMES)):
            tax_ledger_id = None
        else:
            raise BusinessRuleError("Original voucher uses multiple tax ledgers; note allocation is ambiguous")
    elif len(tax_candidates) == 1:
        tax_ledger_id = tax_candidates[0]
    else:
        tax_ledger_id = None
    if len(tax_candidates) > 1 and tax_ledger_id is not None:
        raise BusinessRuleError("Original voucher uses multiple tax ledgers; note allocation is ambiguous")
    _active_ledgers(
        db,
        company_id,
        {account_ledger_id} | ({tax_ledger_id} if tax_ledger_id else set()),
    )
    return account_ledger_id, tax_ledger_id


def post_note_voucher(
    db: Session,
    *,
    company_id: UUID,
    user_id: UUID,
    note_type: VoucherType,
    payload: NoteVoucherCreate,
) -> dict:
    if note_type not in {VoucherType.CREDIT_NOTE, VoucherType.DEBIT_NOTE}:
        raise BusinessRuleError("Note type must be CREDIT_NOTE or DEBIT_NOTE")
    try:
        company = _locked_company(db, company_id)
        _validate_voucher_date(company, payload.voucher_date)
        expected_original_type = (
            VoucherType.SALES
            if note_type == VoucherType.CREDIT_NOTE
            else VoucherType.PURCHASE
        )
        original = db.scalar(
            select(Voucher)
            .where(
                Voucher.id == payload.original_voucher_id,
                Voucher.company_id == company_id,
                Voucher.voucher_type == expected_original_type,
            )
            .with_for_update()
        )
        if original is None:
            raise NotFoundError("Original sales or purchase voucher not found")
        if original.is_reversed:
            raise BusinessRuleError("Cannot return against a reversed voucher")
        if payload.voucher_date < original.voucher_date:
            raise BusinessRuleError("Credit/debit note date cannot be before its original voucher")
        if original.party_ledger_id is None:
            raise BusinessRuleError("Original voucher has no party ledger")

        original_lines = list(
            db.scalars(
                select(VoucherItemLine)
                .where(VoucherItemLine.voucher_id == original.id)
                .order_by(VoucherItemLine.created_at, VoucherItemLine.id)
                .with_for_update()
            )
        )
        if not original_lines:
            raise BusinessRuleError("Original voucher has no returnable item lines")
        returned_rows = db.execute(
            select(
                VoucherItemLine.original_item_line_id,
                func.sum(VoucherItemLine.quantity),
                func.sum(VoucherItemLine.tax_amount),
                func.sum(VoucherItemLine.line_total - VoucherItemLine.tax_amount),
            )
            .join(Voucher, Voucher.id == VoucherItemLine.voucher_id)
            .where(
                Voucher.company_id == company_id,
                Voucher.original_voucher_id == original.id,
                Voucher.voucher_type == note_type,
                Voucher.is_reversed.is_(False),
                VoucherItemLine.original_item_line_id.is_not(None),
            )
            .group_by(VoucherItemLine.original_item_line_id)
        )
        returned_by_line = {}
        returned_tax_by_line = {}
        returned_value_by_line = {}
        for source_id, quantity, tax_amount, taxable_amount in returned_rows:
            returned_by_line[source_id] = quantity
            returned_tax_by_line[source_id] = tax_amount
            returned_value_by_line[source_id] = taxable_amount
        available_by_line = {
            line.id: line.quantity - returned_by_line.get(line.id, ZERO)
            for line in original_lines
        }
        remaining_tax_by_line = {
            line.id: line.tax_amount - returned_tax_by_line.get(line.id, ZERO)
            for line in original_lines
        }
        remaining_value_by_line = {
            line.id: line.line_total
            - line.tax_amount
            - returned_value_by_line.get(line.id, ZERO)
            for line in original_lines
        }
        lines_by_item: dict[UUID, list[VoucherItemLine]] = defaultdict(list)
        for line in original_lines:
            lines_by_item[line.item_id].append(line)

        allocations: list[dict] = []
        for requested_line in payload.items:
            remaining = requested_line.quantity
            for source_line in lines_by_item.get(requested_line.item_id, []):
                available = available_by_line[source_line.id]
                take = min(remaining, available)
                if take <= 0:
                    continue
                is_final_allocation = take == available
                if is_final_allocation:
                    taxable = remaining_value_by_line[source_line.id]
                    tax_amount = remaining_tax_by_line[source_line.id]
                else:
                    taxable = _round_amount(take * source_line.rate)
                    tax_amount = _round_amount(
                        source_line.tax_amount * take / source_line.quantity
                    )
                if source_line.supply_type in {
                    SupplyType.INTRA_STATE,
                    SupplyType.INTER_STATE,
                }:
                    gst_split = split_line_tax(
                        taxable,
                        source_line.tax_percent,
                        source_line.supply_type,
                    )
                    tax_amount = (
                        gst_split["cgst"]
                        + gst_split["sgst"]
                        + gst_split["igst"]
                    )
                allocations.append(
                    {
                        "source_line": source_line,
                        "item_id": source_line.item_id,
                        "quantity": take,
                        "rate": source_line.rate,
                        "tax_percent": source_line.tax_percent,
                        "tax_amount": tax_amount,
                        "taxable_amount": taxable,
                        "line_total": taxable + tax_amount,
                        "supply_type": source_line.supply_type,
                        "gst_split": gst_split if source_line.supply_type in {
                            SupplyType.INTRA_STATE,
                            SupplyType.INTER_STATE,
                        } else {"cgst": ZERO, "sgst": ZERO, "igst": ZERO},
                    }
                )
                available_by_line[source_line.id] -= take
                remaining_value_by_line[source_line.id] -= taxable
                remaining_tax_by_line[source_line.id] -= tax_amount
                remaining -= take
                if remaining == 0:
                    break
            if remaining > 0:
                raise BusinessRuleError(
                    f"Return quantity for item {requested_line.item_id} exceeds the unreturned original quantity"
                )

        account_ledger_id, original_tax_ledger_id = _find_original_note_ledgers(
            db, company_id, original, note_type
        )
        taxable_total = sum(
            (line["taxable_amount"] for line in allocations), ZERO
        )
        tax_total = sum((line["tax_amount"] for line in allocations), ZERO)
        gst_mode = False
        gst_ledgers = {}
        note_splits = []
        if tax_total > 0 and original_tax_ledger_id is None:
            original_supply = original_lines[0].supply_type
            if original_supply not in {SupplyType.INTRA_STATE, SupplyType.INTER_STATE}:
                raise BusinessRuleError("Original voucher has no tax ledger for this return")
            gst_mode = True
            gst_ledgers = ensure_gst_ledgers(db, company_id)
            for allocation in allocations:
                split = split_line_tax(
                    allocation["taxable_amount"],
                    allocation["tax_percent"],
                    original_supply,
                )
                note_splits.append(split)
        if payload.tax_ledger_id is not None:
            if payload.tax_ledger_id != original_tax_ledger_id:
                raise BusinessRuleError("Return tax ledger must match the original voucher")
            _active_ledgers(db, company_id, {payload.tax_ledger_id})
        tax_ledger_id = original_tax_ledger_id if tax_total > 0 else None

        gross_total = taxable_total + tax_total
        voucher = _new_voucher(
            db,
            company_id,
            user_id,
            note_type,
            payload.voucher_date,
            gross_total,
            payload.narration,
            party_ledger_id=original.party_ledger_id,
            original_voucher_id=original.id,
        )
        if note_type == VoucherType.CREDIT_NOTE:
            entries = [
                (account_ledger_id, taxable_total, ZERO),
                (original.party_ledger_id, ZERO, gross_total),
            ]
            if tax_total > 0:
                if gst_mode:
                    names = (
                        ("Output CGST", "cgst"),
                        ("Output SGST", "sgst"),
                        ("Output IGST", "igst"),
                    )
                    for ledger_name, split_key in names:
                        amount = sum((split[split_key] for split in note_splits), ZERO)
                        if amount:
                            entries.append((gst_ledgers[ledger_name].id, amount, ZERO))
                else:
                    entries.append((tax_ledger_id, tax_total, ZERO))
        else:
            entries = [
                (original.party_ledger_id, gross_total, ZERO),
                (account_ledger_id, ZERO, taxable_total),
            ]
            if tax_total > 0:
                if gst_mode:
                    names = (
                        ("Input CGST", "cgst"),
                        ("Input SGST", "sgst"),
                        ("Input IGST", "igst"),
                    )
                    for ledger_name, split_key in names:
                        amount = sum((split[split_key] for split in note_splits), ZERO)
                        if amount:
                            entries.append((gst_ledgers[ledger_name].id, ZERO, amount))
                else:
                    entries.append((tax_ledger_id, ZERO, tax_total))

        for allocation in allocations:
            note_line = VoucherItemLine(
                voucher_id=voucher.id,
                original_item_line_id=allocation["source_line"].id,
                item_id=allocation["item_id"],
                warehouse_id=allocation["source_line"].warehouse_id,
                quantity=allocation["quantity"],
                rate=allocation["rate"],
                tax_percent=allocation["tax_percent"],
                tax_amount=allocation["tax_amount"],
                line_total=allocation["line_total"],
                taxable_amount=allocation["taxable_amount"],
                supply_type=allocation["supply_type"],
                cgst_rate=allocation["tax_percent"] / 2
                if allocation["supply_type"] == SupplyType.INTRA_STATE
                else ZERO,
                cgst_amount=allocation["gst_split"]["cgst"],
                sgst_rate=allocation["tax_percent"] / 2
                if allocation["supply_type"] == SupplyType.INTRA_STATE
                else ZERO,
                sgst_amount=allocation["gst_split"]["sgst"],
                igst_rate=allocation["tax_percent"]
                if allocation["supply_type"] == SupplyType.INTER_STATE
                else ZERO,
                igst_amount=allocation["gst_split"]["igst"],
            )
            db.add(note_line)
            db.flush()
            source_tx = db.scalar(
                select(InventoryTransaction).where(
                    InventoryTransaction.voucher_item_line_id
                    == allocation["source_line"].id,
                    InventoryTransaction.company_id == company_id,
                    InventoryTransaction.direction
                    == (
                        StockDirection.OUT
                        if note_type == VoucherType.CREDIT_NOTE
                        else StockDirection.IN
                    ),
                )
            )
            if source_tx is None:
                raise BusinessRuleError("Original voucher line has no linked inventory movement")
            if note_type == VoucherType.CREDIT_NOTE:
                inventory_service.restore_from_outward_transaction(
                    db,
                    company_id=company_id,
                    reversal_voucher_id=voucher.id,
                    original_out_tx_id=source_tx.id,
                    restore_qty=allocation["quantity"],
                    voucher_item_line_id=note_line.id,
                )
            else:
                inventory_service.reverse_inward_layer(
                    db,
                    company_id=company_id,
                    reversal_voucher_id=voucher.id,
                    original_in_tx_id=source_tx.id,
                    remove_qty=allocation["quantity"],
                    voucher_item_line_id=note_line.id,
                )

        _persist_entries(db, voucher, entries)
        _audit(
            db,
            company_id,
            user_id,
            voucher,
            "voucher.posted",
            {
                "voucher_type": note_type.value,
                "voucher_number": voucher.voucher_number,
                "original_voucher_id": str(original.id),
            },
        )
        _commit_or_raise(db)
        return get_voucher(db, company_id, voucher.id)
    except Exception:
        db.rollback()
        raise


def post_accounting_voucher(
    db: Session,
    *,
    company_id: UUID,
    user_id: UUID,
    payload: AccountingVoucherCreate,
    commit: bool = True,
) -> dict:
    try:
        company = _locked_company(db, company_id)
        _validate_voucher_date(company, payload.voucher_date)
        validate_accounting_voucher_payload(
            db, company_id=company_id, payload=payload
        )
        entry_values = [
            (
                line.ledger_id,
                _round_amount(line.debit_amount),
                _round_amount(line.credit_amount),
            )
            for line in payload.entries
        ]

        total_amount = sum((line[1] for line in entry_values), ZERO)
        voucher = _new_voucher(
            db,
            company_id,
            user_id,
            payload.voucher_type,
            payload.voucher_date,
            total_amount,
            payload.narration,
        )
        _persist_entries(db, voucher, entry_values)
        _audit(
            db,
            company_id,
            user_id,
            voucher,
            "voucher.posted",
            {
                "voucher_type": payload.voucher_type.value,
                "voucher_number": voucher.voucher_number,
            },
        )
        if commit:
            _commit_or_raise(db)
        else:
            db.flush()
        return get_voucher(db, company_id, voucher.id)
    except Exception:
        db.rollback()
        raise


def reverse_voucher(
    db: Session,
    *,
    company_id: UUID,
    user_id: UUID,
    voucher_id: UUID,
    payload: VoucherReverseRequest,
) -> dict:
    try:
        company = _locked_company(db, company_id)
        original = db.scalar(
            select(Voucher)
            .where(
                Voucher.id == voucher_id,
                Voucher.company_id == company_id,
            )
            .with_for_update()
        )
        if original is None:
            raise NotFoundError("Voucher not found")
        if original.is_reversed:
            raise BusinessRuleError("Voucher has already been reversed")
        if original.voucher_type == VoucherType.STOCK_TRANSFER:
            raise BusinessRuleError(
                "Stock transfers must be reversed with a separate stock transfer"
            )
        if original.original_voucher_id is not None:
            source_type = db.scalar(
                select(Voucher.voucher_type).where(
                    Voucher.id == original.original_voucher_id,
                    Voucher.company_id == company_id,
                )
            )
            if source_type == original.voucher_type:
                raise BusinessRuleError("A reversal voucher cannot itself be reversed")

        if original.voucher_type == VoucherType.SALES:
            note_type = VoucherType.CREDIT_NOTE
        elif original.voucher_type == VoucherType.PURCHASE:
            note_type = VoucherType.DEBIT_NOTE
        else:
            note_type = None
        if note_type is not None:
            active_note = db.scalar(
                select(Voucher.id)
                .where(
                    Voucher.company_id == company_id,
                    Voucher.original_voucher_id == original.id,
                    Voucher.voucher_type == note_type,
                    Voucher.is_reversed.is_(False),
                )
                .limit(1)
            )
            if active_note is not None:
                raise BusinessRuleError(
                    "Reverse or void active credit/debit notes before reversing this voucher"
                )

        reversal_date = payload.reversal_date or original.voucher_date
        _validate_voucher_date(company, reversal_date)
        narration = f"Reversal of {original.voucher_number}"
        if payload.reason:
            narration = f"{narration}: {payload.reason.strip()}"
        reversal = _new_voucher(
            db,
            company_id,
            user_id,
            original.voucher_type,
            reversal_date,
            original.total_amount,
            narration,
            party_ledger_id=original.party_ledger_id,
            original_voucher_id=original.id,
        )

        original_entries = list(
            db.scalars(
                select(VoucherEntry)
                .where(VoucherEntry.voucher_id == original.id)
                .order_by(VoucherEntry.created_at, VoucherEntry.id)
                .with_for_update()
            )
        )
        reversed_entries = [
            (entry.ledger_id, entry.credit_amount, entry.debit_amount)
            for entry in original_entries
        ]
        _persist_entries(db, reversal, reversed_entries)

        original_lines = list(
            db.scalars(
                select(VoucherItemLine)
                .where(VoucherItemLine.voucher_id == original.id)
                .order_by(VoucherItemLine.created_at, VoucherItemLine.id)
            )
        )
        reversed_line_ids: dict[UUID, UUID] = {}
        for original_line in original_lines:
            reversed_line = VoucherItemLine(
                voucher_id=reversal.id,
                original_item_line_id=original_line.id,
                item_id=original_line.item_id,
                warehouse_id=original_line.warehouse_id,
                quantity=original_line.quantity,
                rate=original_line.rate,
                tax_percent=original_line.tax_percent,
                tax_amount=original_line.tax_amount,
                line_total=original_line.line_total,
                taxable_amount=original_line.taxable_amount,
                supply_type=original_line.supply_type,
                cgst_rate=original_line.cgst_rate,
                cgst_amount=original_line.cgst_amount,
                sgst_rate=original_line.sgst_rate,
                sgst_amount=original_line.sgst_amount,
                igst_rate=original_line.igst_rate,
                igst_amount=original_line.igst_amount,
            )
            db.add(reversed_line)
            db.flush()
            reversed_line_ids[original_line.id] = reversed_line.id

        movements = list(
            db.scalars(
                select(InventoryTransaction)
                .where(
                    InventoryTransaction.company_id == company_id,
                    InventoryTransaction.voucher_id == original.id,
                )
                .order_by(InventoryTransaction.created_at, InventoryTransaction.id)
                .with_for_update()
            )
        )
        for movement in movements:
            reversal_line_id = (
                reversed_line_ids.get(movement.voucher_item_line_id)
                if movement.voucher_item_line_id is not None
                else None
            )
            if original.voucher_type in {VoucherType.SALES, VoucherType.DEBIT_NOTE}:
                if movement.direction != StockDirection.OUT:
                    raise BusinessRuleError("Unexpected inventory direction for voucher reversal")
                inventory_service.restore_from_outward_transaction(
                    db,
                    company_id=company_id,
                    reversal_voucher_id=reversal.id,
                    original_out_tx_id=movement.id,
                    voucher_item_line_id=reversal_line_id,
                )
            elif original.voucher_type == VoucherType.PURCHASE:
                if movement.direction != StockDirection.IN:
                    raise BusinessRuleError("Unexpected inventory direction for voucher reversal")
                inventory_service.reverse_inward_layer(
                    db,
                    company_id=company_id,
                    reversal_voucher_id=reversal.id,
                    original_in_tx_id=movement.id,
                    voucher_item_line_id=reversal_line_id,
                )
            elif original.voucher_type == VoucherType.CREDIT_NOTE:
                if movement.direction != StockDirection.IN:
                    raise BusinessRuleError("Unexpected inventory direction for voucher reversal")
                inventory_service.reverse_restoration_transaction(
                    db,
                    company_id=company_id,
                    reversal_voucher_id=reversal.id,
                    original_restoration_tx_id=movement.id,
                    voucher_item_line_id=reversal_line_id,
                )

        original.is_reversed = True
        original.reversed_by_voucher_id = reversal.id
        _audit(
            db,
            company_id,
            user_id,
            reversal,
            "voucher.reversed",
            {
                "original_voucher_id": str(original.id),
                "original_voucher_number": original.voucher_number,
            },
        )
        _commit_or_raise(db)
        return get_voucher(db, company_id, reversal.id)
    except Exception:
        db.rollback()
        raise


def _voucher_response(db: Session, voucher: Voucher) -> dict:
    entries = list(
        db.scalars(
            select(VoucherEntry)
            .where(VoucherEntry.voucher_id == voucher.id)
            .order_by(VoucherEntry.created_at, VoucherEntry.id)
        )
    )
    item_lines = list(
        db.scalars(
            select(VoucherItemLine)
            .where(VoucherItemLine.voucher_id == voucher.id)
            .order_by(VoucherItemLine.created_at, VoucherItemLine.id)
        )
    )
    return {
        "id": voucher.id,
        "voucher_type": voucher.voucher_type,
        "voucher_number": voucher.voucher_number,
        "voucher_date": voucher.voucher_date,
        "party_ledger_id": voucher.party_ledger_id,
        "narration": voucher.narration,
        "total_amount": voucher.total_amount,
        "is_reversed": voucher.is_reversed,
        "reversed_by_voucher_id": voucher.reversed_by_voucher_id,
        "original_voucher_id": voucher.original_voucher_id,
        "created_by": voucher.created_by,
        "entries": entries,
        "items": item_lines,
    }


def get_voucher(db: Session, company_id: UUID, voucher_id: UUID) -> dict:
    voucher = db.scalar(
        select(Voucher).where(
            Voucher.id == voucher_id,
            Voucher.company_id == company_id,
        )
    )
    if voucher is None:
        raise NotFoundError("Voucher not found")
    return _voucher_response(db, voucher)


def list_vouchers(
    db: Session,
    company_id: UUID,
    *,
    voucher_type: VoucherType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    party_ledger_id: UUID | None = None,
    include_reversed: bool = False,
) -> list[Voucher]:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise BusinessRuleError("date_from must be on or before date_to")
    query = select(Voucher).where(Voucher.company_id == company_id)
    if voucher_type is not None:
        query = query.where(Voucher.voucher_type == voucher_type)
    if date_from is not None:
        query = query.where(Voucher.voucher_date >= date_from)
    if date_to is not None:
        query = query.where(Voucher.voucher_date <= date_to)
    if party_ledger_id is not None:
        query = query.where(Voucher.party_ledger_id == party_ledger_id)
    if not include_reversed:
        query = query.where(Voucher.is_reversed.is_(False))
    return list(
        db.scalars(
            query.order_by(Voucher.voucher_date.desc(), Voucher.created_at.desc())
        )
    )
