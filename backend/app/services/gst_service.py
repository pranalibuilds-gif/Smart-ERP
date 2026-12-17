import re
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounting import AccountGroup, BalanceType, Ledger
from app.models.company import Company
from app.models.voucher import SupplyType


GST_LEDGER_NAMES = (
    "Output CGST",
    "Output SGST",
    "Output IGST",
    "Input CGST",
    "Input SGST",
    "Input IGST",
)
TWO_PLACES = Decimal("0.01")


def normalize_state_code(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip().upper()
    match = re.search(r"\d{2}", value)
    if match:
        code = match.group(0)
    elif re.fullmatch(r"[A-Z]{2}", value):
        code = value
    else:
        return None
    if re.fullmatch(r"\d{2}", code):
        return code
    return None


def state_code_from_tax_id(tax_id: str | None) -> str | None:
    if not tax_id:
        return None
    digits = re.sub(r"\D", "", tax_id)
    return digits[:2] if len(digits) >= 2 else None


def resolve_state_code(
    state_code: str | None,
    tax_id: str | None,
) -> str | None:
    normalized = normalize_state_code(state_code)
    if normalized:
        return normalized
    return state_code_from_tax_id(tax_id)


def determine_supply_type(company: Company, party: Ledger) -> SupplyType:
    company_code = resolve_state_code(company.state_code, company.tax_id)
    party_code = resolve_state_code(party.state_code, party.gst_or_tax_id)
    if not company_code or not party_code:
        return SupplyType.NONE
    if company_code == party_code:
        return SupplyType.INTRA_STATE
    return SupplyType.INTER_STATE


def split_line_tax(
    taxable_amount: Decimal,
    tax_percent: Decimal,
    supply_type: SupplyType,
) -> dict[str, Decimal]:
    total_tax = (taxable_amount * tax_percent / Decimal("100")).quantize(
        TWO_PLACES, rounding=ROUND_HALF_UP
    )
    if supply_type == SupplyType.INTRA_STATE:
        cgst = (total_tax / Decimal("2")).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )
        return {
            "cgst": cgst,
            "sgst": total_tax - cgst,
            "igst": Decimal("0"),
        }
    if supply_type == SupplyType.INTER_STATE:
        return {
            "cgst": Decimal("0"),
            "sgst": Decimal("0"),
            "igst": total_tax,
        }
    return {
        "cgst": Decimal("0"),
        "sgst": Decimal("0"),
        "igst": Decimal("0"),
    }


def ensure_gst_ledgers(db: Session, company_id: UUID) -> dict[str, Ledger]:
    duties = db.scalar(
        select(AccountGroup).where(
            AccountGroup.company_id == company_id,
            AccountGroup.name == "Duties & Taxes",
        )
    )
    if duties is None:
        raise RuntimeError("Duties & Taxes account group is not seeded")

    existing = {
        ledger.name: ledger
        for ledger in db.scalars(
            select(Ledger).where(
                Ledger.company_id == company_id,
                Ledger.name.in_(GST_LEDGER_NAMES),
            )
        )
    }
    for name in GST_LEDGER_NAMES:
        if name not in existing:
            ledger = Ledger(
                company_id=company_id,
                group_id=duties.id,
                name=name,
                opening_balance=Decimal("0"),
                opening_balance_type=BalanceType.CR,
                is_active=True,
            )
            db.add(ledger)
            db.flush()
            existing[name] = ledger
    return existing
