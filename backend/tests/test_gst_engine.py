from decimal import Decimal

from app.models.voucher import SupplyType
from app.services.gst_service import (
    determine_supply_type,
    split_line_tax,
)


class GstCompany:
    state_code = "27"
    tax_id = None


class GstParty:
    state_code = "27"
    gst_or_tax_id = None


def test_intra_state_tax_split():
    split = split_line_tax(
        Decimal("100.00"),
        Decimal("18"),
        SupplyType.INTRA_STATE,
    )
    assert split["cgst"] == Decimal("9.00")
    assert split["sgst"] == Decimal("9.00")
    assert split["igst"] == Decimal("0")


def test_inter_state_tax_split():
    split = split_line_tax(
        Decimal("100.00"),
        Decimal("18"),
        SupplyType.INTER_STATE,
    )
    assert split["igst"] == Decimal("18.00")
    assert split["cgst"] == Decimal("0")
    assert split["sgst"] == Decimal("0")


def test_odd_paisa_split_reconciles():
    split = split_line_tax(
        Decimal("0.10"),
        Decimal("5"),
        SupplyType.INTRA_STATE,
    )
    assert split["cgst"] == Decimal("0.01")
    assert split["sgst"] == Decimal("0.00")
    assert split["cgst"] + split["sgst"] == Decimal("0.01")


def test_supply_type_uses_state_codes():
    party = GstParty()
    assert determine_supply_type(GstCompany(), party) == SupplyType.INTRA_STATE
    party.state_code = "29"
    assert determine_supply_type(GstCompany(), party) == SupplyType.INTER_STATE
