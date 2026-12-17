from decimal import Decimal
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import select

from test_vouchers import create_workspace
from app.core.database import SessionLocal
from app.models.user import User, UserRole


def _patch_state(client, workspace, entity, entity_id, state_code):
    if entity == "company":
        url = f"/api/v1/companies/{entity_id}"
    else:
        url = f"/api/v1/masters/ledgers/{entity_id}"
    response = client.patch(
        url,
        headers=workspace["headers"],
        json={"state_code": state_code},
    )
    assert response.status_code == 200, response.text


def test_gst_register_summary_excel_and_note_parity(client):
    workspace = create_workspace(client, "gst-reports@example.com")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "gst-reports@example.com"))
        user.role = UserRole.ADMIN
        db.commit()
    company_id = workspace["company"]["id"]
    _patch_state(client, workspace, "company", company_id, "27")
    _patch_state(
        client,
        workspace,
        "ledger",
        workspace["ledgers"]["customer"],
        "27",
    )
    _patch_state(
        client,
        workspace,
        "ledger",
        workspace["ledgers"]["supplier"],
        "29",
    )

    sales = client.post(
        "/api/v1/vouchers/sales",
        headers=workspace["headers"],
        json={
            "voucher_date": "2026-05-10",
            "party_ledger_id": workspace["ledgers"]["customer"],
            "account_ledger_id": workspace["ledgers"]["sales"],
            "items": [{
                "item_id": workspace["item"]["id"],
                "quantity": "2",
                "rate": "100",
                "tax_percent": "10",
            }],
        },
    )
    assert sales.status_code == 201, sales.text

    credit_note = client.post(
        "/api/v1/vouchers/credit-notes",
        headers=workspace["headers"],
        json={
            "original_voucher_id": sales.json()["id"],
            "voucher_date": "2026-05-11",
            "items": [{
                "item_id": workspace["item"]["id"],
                "quantity": "1",
            }],
        },
    )
    assert credit_note.status_code == 201, credit_note.text

    register = client.get(
        "/api/v1/reports/gst-register",
        headers=workspace["headers"],
        params={"date_from": "2026-04-01", "date_to": "2027-03-31", "section": "sales"},
    )
    assert register.status_code == 200, register.text
    payload = register.json()
    sales_row = next(row for row in payload["rows"] if row["voucher_number"] == sales.json()["voucher_number"])
    assert Decimal(sales_row["cgst_amount"]) == Decimal("10.0000")
    assert Decimal(sales_row["sgst_amount"]) == Decimal("10.0000")
    note_row = next(row for row in payload["rows"] if row["voucher_number"] == credit_note.json()["voucher_number"])
    assert Decimal(note_row["cgst_amount"]) == Decimal("-5.0000")
    assert Decimal(note_row["sgst_amount"]) == Decimal("-5.0000")

    purchase = client.post(
        "/api/v1/vouchers/purchases",
        headers=workspace["headers"],
        json={
            "voucher_date": "2026-05-12",
            "party_ledger_id": workspace["ledgers"]["supplier"],
            "account_ledger_id": workspace["ledgers"]["purchase"],
            "items": [{
                "item_id": workspace["item"]["id"],
                "quantity": "2",
                "rate": "100",
                "tax_percent": "10",
            }],
        },
    )
    assert purchase.status_code == 201, purchase.text
    debit_note = client.post(
        "/api/v1/vouchers/debit-notes",
        headers=workspace["headers"],
        json={
            "original_voucher_id": purchase.json()["id"],
            "voucher_date": "2026-05-13",
            "items": [{
                "item_id": workspace["item"]["id"],
                "quantity": "1",
            }],
        },
    )
    assert debit_note.status_code == 201, debit_note.text
    purchase_register = client.get(
        "/api/v1/reports/gst-register",
        headers=workspace["headers"],
        params={"date_from": "2026-04-01", "date_to": "2027-03-31", "section": "purchases"},
    )
    assert purchase_register.status_code == 200, purchase_register.text
    purchase_payload = purchase_register.json()
    purchase_row = next(
        row for row in purchase_payload["rows"]
        if row["voucher_number"] == purchase.json()["voucher_number"]
    )
    assert Decimal(purchase_row["igst_amount"]) == Decimal("20.0000")
    debit_row = next(
        row for row in purchase_payload["rows"]
        if row["voucher_number"] == debit_note.json()["voucher_number"]
    )
    assert Decimal(debit_row["igst_amount"]) == Decimal("-10.0000")

    summary = client.get(
        "/api/v1/reports/gst-summary",
        headers=workspace["headers"],
        params={"date_from": "2026-04-01", "date_to": "2027-03-31"},
    )
    assert summary.status_code == 200, summary.text

    excel = client.get(
        "/api/v1/exports/reports/gst-register/excel",
        headers=workspace["headers"],
        params={"date_from": "2026-04-01", "date_to": "2027-03-31", "section": "sales"},
    )
    assert excel.status_code == 200
    workbook = load_workbook(BytesIO(excel.content))
    assert workbook.active.title == "GST Register"

    pdf = client.get(
        f"/api/v1/exports/invoices/{sales.json()['id']}/pdf",
        headers=workspace["headers"],
    )
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")
