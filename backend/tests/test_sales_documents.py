from decimal import Decimal

from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.models.company import Company
from app.models.accounting import Ledger
from app.models.voucher import Voucher, VoucherEntry
from app.models.inventory import StockLayer

from test_vouchers import create_workspace


def test_prebilling_create_and_conversion(client):
    workspace = create_workspace(client, "sales-doc@example.com")
    headers = workspace["headers"]
    with SessionLocal() as db:
        company = db.get(Company, workspace["company"]["id"])
        company.state_code = "27"
        party = db.get(Ledger, workspace["ledgers"]["customer"])
        party.state_code = "27"
        db.commit()

    with SessionLocal() as db:
        before_vouchers = db.scalar(
            select(func.count(Voucher.id)).where(Voucher.company_id == company.id)
        )
        before_layers = db.scalar(
            select(func.count(StockLayer.id)).where(
                StockLayer.company_id == company.id
            )
        )

    created = client.post(
        "/api/v1/sales-documents",
        headers=headers,
        json={
            "document_type": "QUOTATION",
            "document_date": "2026-05-10",
            "party_ledger_id": workspace["ledgers"]["customer"],
            "sales_ledger_id": workspace["ledgers"]["sales"],
            "items": [{
                "item_id": workspace["item"]["id"],
                "quantity": "1",
                "rate": "100",
                "tax_percent": "10",
            }],
        },
    )
    assert created.status_code == 201, created.text
    doc = created.json()
    assert doc["status"] == "DRAFT"
    assert Decimal(str(doc["cgst_total"])) == Decimal("5")
    assert Decimal(str(doc["sgst_total"])) == Decimal("5")
    with SessionLocal() as db:
        assert db.scalar(
            select(func.count(Voucher.id)).where(Voucher.company_id == company.id)
        ) == before_vouchers
        assert db.scalar(
            select(func.count(StockLayer.id)).where(
                StockLayer.company_id == company.id
            )
        ) == before_layers

    estimate = client.post(
        "/api/v1/sales-documents",
        headers=headers,
        json={
            "document_type": "ESTIMATE",
            "document_date": "2026-05-10",
            "party_ledger_id": workspace["ledgers"]["customer"],
            "sales_ledger_id": workspace["ledgers"]["sales"],
            "items": [{
                "item_id": workspace["item"]["id"],
                "quantity": "1",
                "rate": "200",
                "tax_percent": "10",
            }],
        },
    )
    proforma = client.post(
        "/api/v1/sales-documents",
        headers=headers,
        json={
            "document_type": "PROFORMA",
            "document_date": "2026-05-10",
            "party_ledger_id": workspace["ledgers"]["customer"],
            "sales_ledger_id": workspace["ledgers"]["sales"],
            "items": [{
                "item_id": workspace["item"]["id"],
                "quantity": "1",
                "rate": "300",
                "tax_percent": "10",
            }],
        },
    )
    assert estimate.status_code == 201, estimate.text
    assert proforma.status_code == 201, proforma.text
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Voucher.id)).where(Voucher.company_id == company.id)) == before_vouchers
        assert db.scalar(select(func.count(StockLayer.id)).where(StockLayer.company_id == company.id)) == before_layers

    updated = client.patch(
        f"/api/v1/sales-documents/{doc['id']}",
        headers=headers,
        json={"items": [{
            "item_id": workspace["item"]["id"],
            "quantity": "2",
            "rate": "150",
            "tax_percent": "10",
        }]},
    )
    assert updated.status_code == 200, updated.text
    assert Decimal(str(updated.json()["taxable_total"])) == Decimal("300")
    assert Decimal(str(updated.json()["cgst_total"])) == Decimal("15")
    assert Decimal(str(updated.json()["sgst_total"])) == Decimal("15")

    for status in ("SENT", "APPROVED"):
        response = client.post(
            f"/api/v1/sales-documents/{doc['id']}/status",
            headers=headers,
            json={"status": status},
        )
        assert response.status_code == 200, response.text

    immutable = client.patch(
        f"/api/v1/sales-documents/{doc['id']}",
        headers=headers,
        json={"notes": "not editable now"},
    )
    assert immutable.status_code == 422

    other_workspace = create_workspace(client, "sales-doc-other@example.com")
    cross_company = client.get(
        f"/api/v1/sales-documents/{doc['id']}",
        headers=other_workspace["headers"],
    )
    assert cross_company.status_code == 404

    converted = client.post(
        f"/api/v1/sales-documents/{doc['id']}/convert",
        headers=headers,
        json={"voucher_date": "2026-05-11"},
    )
    assert converted.status_code == 200, converted.text
    assert converted.json()["voucher_type"] == "SALES"
    converted_payload = converted.json()
    assert Decimal(str(converted_payload["items"][0]["cgst_amount"])) == Decimal("15")
    assert Decimal(str(converted_payload["items"][0]["sgst_amount"])) == Decimal("15")
    with SessionLocal() as db:
        gst_names = set(
            db.scalars(
                select(Ledger.name)
                .join(VoucherEntry, VoucherEntry.ledger_id == Ledger.id)
                .where(VoucherEntry.voucher_id == converted_payload["id"])
            )
        )
        assert {"Output CGST", "Output SGST"}.issubset(gst_names)
        remaining = db.scalar(
            select(func.sum(StockLayer.remaining_qty)).where(
                StockLayer.company_id == company.id
            )
        )
        assert Decimal(str(remaining)) == Decimal("8")

    double = client.post(
        f"/api/v1/sales-documents/{doc['id']}/convert",
        headers=headers,
        json={"voucher_date": "2026-05-11"},
    )
    assert double.status_code == 422


def test_insufficient_stock_conversion_rolls_back_document(client):
    workspace = create_workspace(client, "sales-doc-stock@example.com", opening_quantity="1")
    with SessionLocal() as db:
        company = db.get(Company, workspace["company"]["id"])
        company.state_code = "27"
        party = db.get(Ledger, workspace["ledgers"]["customer"])
        party.state_code = "27"
        db.commit()
    created = client.post(
        "/api/v1/sales-documents",
        headers=workspace["headers"],
        json={
            "document_type": "ESTIMATE",
            "document_date": "2026-05-10",
            "party_ledger_id": workspace["ledgers"]["customer"],
            "sales_ledger_id": workspace["ledgers"]["sales"],
            "items": [{
                "item_id": workspace["item"]["id"],
                "quantity": "2",
                "rate": "100",
                "tax_percent": "10",
            }],
        },
    )
    assert created.status_code == 201, created.text
    doc_id = created.json()["id"]
    for next_status in ("SENT", "APPROVED"):
        response = client.post(
            f"/api/v1/sales-documents/{doc_id}/status",
            headers=workspace["headers"],
            json={"status": next_status},
        )
        assert response.status_code == 200
    with SessionLocal() as db:
        voucher_count = db.scalar(
            select(func.count(Voucher.id)).where(
                Voucher.company_id == workspace["company"]["id"]
            )
        )
        stock_quantity = db.scalar(
            select(func.sum(StockLayer.remaining_qty)).where(
                StockLayer.company_id == workspace["company"]["id"]
            )
        )
    failed = client.post(
        f"/api/v1/sales-documents/{doc_id}/convert",
        headers=workspace["headers"],
        json={"voucher_date": "2026-05-11"},
    )
    assert failed.status_code == 422
    detail = client.get(f"/api/v1/sales-documents/{doc_id}", headers=workspace["headers"])
    assert detail.status_code == 200
    assert detail.json()["document"]["status"] == "APPROVED"
    assert detail.json()["document"]["converted_voucher_id"] is None
    with SessionLocal() as db:
        assert db.scalar(
            select(func.count(Voucher.id)).where(
                Voucher.company_id == workspace["company"]["id"]
            )
        ) == voucher_count
        assert db.scalar(
            select(func.sum(StockLayer.remaining_qty)).where(
                StockLayer.company_id == workspace["company"]["id"]
            )
        ) == stock_quantity

