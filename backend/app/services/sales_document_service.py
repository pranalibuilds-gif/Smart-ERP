from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.models.accounting import AccountGroup, Ledger
from app.models.audit import AuditLog
from app.models.company import Company
from app.models.inventory import StockItem
from app.models.sales_document import (
    SalesDocument,
    SalesDocumentLine,
    SalesDocumentStatus,
    SalesDocumentType,
)
from app.models.voucher import SupplyType, VoucherType
from app.services.gst_service import determine_supply_type, split_line_tax
from app.schemas.vouchers import ItemVoucherCreate, VoucherItemInput
from app.services.voucher_service import post_item_voucher


ZERO = Decimal("0")
TWO = Decimal("0.01")
FOUR = Decimal("0.0001")

TRANSITIONS = {
    SalesDocumentStatus.DRAFT: {SalesDocumentStatus.SENT, SalesDocumentStatus.CANCELLED},
    SalesDocumentStatus.SENT: {SalesDocumentStatus.APPROVED, SalesDocumentStatus.EXPIRED, SalesDocumentStatus.CANCELLED},
    SalesDocumentStatus.APPROVED: {SalesDocumentStatus.CONVERTED, SalesDocumentStatus.EXPIRED, SalesDocumentStatus.CANCELLED},
}


def _money(value: Decimal) -> Decimal:
    return value.quantize(FOUR, rounding=ROUND_HALF_UP)


def _owned(db: Session, company: Company, ledger_id: UUID) -> Ledger:
    ledger = db.scalar(
        select(Ledger).where(Ledger.id == ledger_id, Ledger.company_id == company.id)
    )
    if ledger is None:
        raise NotFoundError("Ledger not found")
    return ledger


def _number(db: Session, company: Company, kind: SalesDocumentType) -> str:
    prefix = {"QUOTATION": "QTN", "ESTIMATE": "EST", "PROFORMA": "PRO"}[kind.value]
    numbers = db.scalars(
        select(SalesDocument.document_number).where(
            SalesDocument.company_id == company.id,
            SalesDocument.document_type == kind,
        )
    )
    highest = 0
    for number in numbers:
        suffix = number.rsplit("-", 1)[-1]
        if suffix.isdigit():
            highest = max(highest, int(suffix))
    return f"{prefix}-{highest + 1:04d}"


def _calculate(db: Session, company: Company, party_id: UUID, lines):
    party = _owned(db, company, party_id)
    supply = determine_supply_type(company, party)
    totals = [ZERO, ZERO, ZERO, ZERO, ZERO, ZERO]
    calculated = []
    for input_line in lines:
        item = db.scalar(
            select(StockItem).where(
                StockItem.id == input_line.item_id,
                StockItem.company_id == company.id,
                StockItem.is_active.is_(True),
            )
        )
        if item is None:
            raise NotFoundError("Stock item not found")
        tax_percent = input_line.tax_percent if input_line.tax_percent is not None else item.tax_percent
        taxable = _money(input_line.quantity * input_line.rate)
        split = split_line_tax(taxable, tax_percent, supply)
        tax = split["cgst"] + split["sgst"] + split["igst"]
        calculated.append({
            "item_id": item.id,
            "quantity": input_line.quantity,
            "rate": input_line.rate,
            "tax_percent": tax_percent,
            "taxable_amount": taxable,
            "cgst_amount": split["cgst"],
            "sgst_amount": split["sgst"],
            "igst_amount": split["igst"],
            "tax_amount": tax,
            "line_total": taxable + tax,
        })
        totals[0] += taxable
        totals[1] += split["cgst"]
        totals[2] += split["sgst"]
        totals[3] += split["igst"]
        totals[4] += tax
        totals[5] += taxable + tax
    return supply, calculated, [_money(v) for v in totals]


def create_document(db: Session, *, company: Company, user_id: UUID, payload) -> SalesDocument:
    db.execute(select(Company).where(Company.id == company.id).with_for_update())
    kind = SalesDocumentType(payload.document_type)
    party = _owned(db, company, payload.party_ledger_id)
    sales = _owned(db, company, payload.sales_ledger_id)
    supply, lines, totals = _calculate(db, company, party.id, payload.items)
    if supply == SupplyType.NONE:
        raise BusinessRuleError("Company and party GST state codes are required")
    doc = SalesDocument(
        company_id=company.id,
        document_type=kind,
        document_number=_number(db, company, kind),
        document_date=payload.document_date,
        valid_until=payload.valid_until,
        party_ledger_id=party.id,
        sales_ledger_id=sales.id,
        supply_type=supply,
        taxable_total=totals[0],
        cgst_total=totals[1],
        sgst_total=totals[2],
        igst_total=totals[3],
        tax_total=totals[4],
        gross_total=totals[5],
        status=SalesDocumentStatus.DRAFT,
        notes=payload.notes,
        created_by=user_id,
    )
    db.add(doc)
    db.flush()
    db.add_all([SalesDocumentLine(document_id=doc.id, **line) for line in lines])
    db.commit()
    db.refresh(doc)
    return doc


def get_document(db: Session, company: Company, document_id: UUID) -> SalesDocument:
    doc = db.scalar(select(SalesDocument).where(SalesDocument.id == document_id, SalesDocument.company_id == company.id))
    if doc is None:
        raise NotFoundError("Sales document not found")
    return doc


def update_draft(db: Session, company: Company, document_id: UUID, payload) -> SalesDocument:
    doc = get_document(db, company, document_id)
    if doc.status != SalesDocumentStatus.DRAFT:
        raise BusinessRuleError("Only DRAFT documents can be updated")
    if payload.party_ledger_id is not None:
        doc.party_ledger_id = _owned(db, company, payload.party_ledger_id).id
    if payload.sales_ledger_id is not None:
        doc.sales_ledger_id = _owned(db, company, payload.sales_ledger_id).id
    for field in ("document_date", "valid_until", "notes"):
        value = getattr(payload, field)
        if value is not None:
            setattr(doc, field, value)
    if payload.items is not None:
        for line in list(db.scalars(select(SalesDocumentLine).where(SalesDocumentLine.document_id == doc.id))):
            db.delete(line)
        db.flush()
        supply, lines, totals = _calculate(db, company, doc.party_ledger_id, payload.items)
        doc.supply_type = supply
        doc.taxable_total, doc.cgst_total, doc.sgst_total, doc.igst_total, doc.tax_total, doc.gross_total = totals
        db.add_all([SalesDocumentLine(document_id=doc.id, **line) for line in lines])
    db.commit()
    db.refresh(doc)
    return doc


def transition_status(db: Session, company: Company, document_id: UUID, status: str) -> SalesDocument:
    doc = get_document(db, company, document_id)
    try:
        new_status = SalesDocumentStatus(status)
    except ValueError as exc:
        raise BusinessRuleError("Invalid sales document status") from exc
    if new_status not in TRANSITIONS.get(doc.status, set()):
        raise BusinessRuleError(f"Invalid document transition: {doc.status.value} -> {new_status.value}")
    doc.status = new_status
    db.commit()
    db.refresh(doc)
    return doc


def convert_document(db: Session, *, company: Company, user_id: UUID, document_id: UUID, voucher_date: date | None) -> dict:
    doc = db.scalar(
        select(SalesDocument)
        .where(SalesDocument.id == document_id, SalesDocument.company_id == company.id)
        .with_for_update()
    )
    if doc is None:
        raise NotFoundError("Sales document not found")
    if doc.status != SalesDocumentStatus.APPROVED or doc.converted_voucher_id is not None:
        raise BusinessRuleError("Only an approved, unconverted document can be converted")
    lines = list(db.scalars(select(SalesDocumentLine).where(SalesDocumentLine.document_id == doc.id)))
    payload = ItemVoucherCreate(
        voucher_date=voucher_date or doc.document_date,
        party_ledger_id=doc.party_ledger_id,
        account_ledger_id=doc.sales_ledger_id,
        tax_ledger_id=None,
        narration=f"Converted from {doc.document_number}",
        items=[
            VoucherItemInput(
                item_id=line.item_id,
                quantity=line.quantity,
                rate=line.rate,
                tax_percent=line.tax_percent,
            )
            for line in lines
        ],
    )
    voucher = post_item_voucher(
        db,
        company_id=company.id,
        user_id=user_id,
        voucher_type=VoucherType.SALES,
        payload=payload,
        commit=False,
    )
    voucher_id = voucher["id"]
    doc.converted_voucher_id = voucher_id
    doc.status = SalesDocumentStatus.CONVERTED
    db.add(AuditLog(
        company_id=company.id,
        user_id=user_id,
        action="sales_document.converted",
        entity_type="sales_document",
        entity_id=doc.id,
        details={"voucher_id": str(voucher_id), "document_number": doc.document_number},
    ))
    db.commit()
    db.refresh(doc)
    return voucher
