from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.inventory import (
    FifoConsumption,
    InventoryTransaction,
    StockDirection,
    StockLayer,
)
from app.models.voucher import Voucher, VoucherEntry, VoucherItemLine, VoucherType


def register(client, email):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "secure-pass",
            "full_name": "Warehouse Tester",
        },
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def company_headers(token, company_id):
    return {
        "Authorization": f"Bearer {token}",
        "X-Company-ID": str(company_id),
    }


def create_company(client, token, name):
    response = client.post(
        "/api/v1/companies",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": name,
            "fy_start": "2026-04-01",
            "fy_end": "2027-03-31",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_warehouse_fifo_transfer_and_reporting(client):
    token = register(client, "warehouse-transfer@example.com")
    company = create_company(client, token, "Warehouse Transfer Company")
    headers = company_headers(token, company["id"])

    warehouses_response = client.get("/api/v1/inventory/warehouses", headers=headers)
    assert warehouses_response.status_code == 200
    main = next(
        warehouse
        for warehouse in warehouses_response.json()
        if warehouse["is_default"]
    )
    assert (main["name"], main["code"]) == ("Main Warehouse", "MAIN")

    retail_response = client.post(
        "/api/v1/inventory/warehouses",
        headers=headers,
        json={"name": "Retail Store", "code": "retail"},
    )
    assert retail_response.status_code == 201, retail_response.text
    retail = retail_response.json()
    assert retail["code"] == "RETAIL"

    groups = {
        group["name"]: group["id"]
        for group in client.get("/api/v1/masters/groups", headers=headers).json()
    }
    unit = client.post(
        "/api/v1/masters/units",
        headers=headers,
        json={"name": "Warehouse Piece", "symbol": "WPC"},
    )
    stock_group = client.post(
        "/api/v1/masters/stock-groups",
        headers=headers,
        json={"name": "Warehouse Goods"},
    )
    assert unit.status_code == 201
    assert stock_group.status_code == 201
    item = client.post(
        "/api/v1/masters/items",
        headers=headers,
        json={
            "name": "Layered Warehouse Item",
            "sku": "WH-ITEM-1",
            "unit_id": unit.json()["id"],
            "stock_group_id": stock_group.json()["id"],
            "opening_quantity": "5",
            "opening_rate": "100",
        },
    )
    assert item.status_code == 201, item.text
    supplier = client.post(
        "/api/v1/masters/ledgers",
        headers=headers,
        json={"name": "Warehouse Supplier", "group_id": groups["Sundry Creditors"]},
    )
    purchase_ledger = client.post(
        "/api/v1/masters/ledgers",
        headers=headers,
        json={"name": "Warehouse Purchases", "group_id": groups["Purchase Accounts"]},
    )
    customer = client.post(
        "/api/v1/masters/ledgers",
        headers=headers,
        json={"name": "Warehouse Customer", "group_id": groups["Sundry Debtors"]},
    )
    sales_ledger = client.post(
        "/api/v1/masters/ledgers",
        headers=headers,
        json={"name": "Warehouse Sales", "group_id": groups["Sales Accounts"]},
    )
    assert all(
        response.status_code == 201
        for response in (supplier, purchase_ledger, customer, sales_ledger)
    )

    purchase = client.post(
        "/api/v1/vouchers/purchases",
        headers=headers,
        json={
            "voucher_date": "2026-04-02",
            "party_ledger_id": supplier.json()["id"],
            "account_ledger_id": purchase_ledger.json()["id"],
            "items": [
                {"item_id": item.json()["id"], "quantity": "5", "rate": "150"}
            ],
        },
    )
    assert purchase.status_code == 201, purchase.text

    retail_sale_without_stock = client.post(
        "/api/v1/vouchers/sales",
        headers=headers,
        json={
            "voucher_date": "2026-04-03",
            "party_ledger_id": customer.json()["id"],
            "account_ledger_id": sales_ledger.json()["id"],
            "items": [
                {
                    "item_id": item.json()["id"],
                    "warehouse_id": retail["id"],
                    "quantity": "1",
                    "rate": "300",
                }
            ],
        },
    )
    assert retail_sale_without_stock.status_code == 422

    summary_before = client.get("/api/v1/reports/stock-summary", headers=headers)
    profit_before = client.get("/api/v1/reports/profit-loss", headers=headers)
    trial_balance_before = client.get("/api/v1/reports/trial-balance", headers=headers)
    assert summary_before.status_code == profit_before.status_code == 200
    assert trial_balance_before.status_code == 200
    initial_value = Decimal(summary_before.json()["total_closing_value"])

    transfer = client.post(
        "/api/v1/inventory/transfers",
        headers=headers,
        json={
            "transfer_date": "2026-04-04",
            "item_id": item.json()["id"],
            "quantity": "7",
            "source_warehouse_id": main["id"],
            "destination_warehouse_id": retail["id"],
        },
    )
    assert transfer.status_code == 201, transfer.text
    transfer_data = transfer.json()
    assert transfer_data["voucher_number"] == "TRF-0001"
    assert Decimal(transfer_data["total_value"]) == Decimal("800.0000")

    with SessionLocal() as db:
        transfer_voucher = db.get(Voucher, transfer_data["voucher_id"])
        assert transfer_voucher is not None
        assert transfer_voucher.voucher_type == VoucherType.STOCK_TRANSFER
        assert transfer_voucher.total_amount == Decimal("0.0000")
        assert (
            db.scalar(
                select(VoucherEntry.id).where(
                    VoucherEntry.voucher_id == transfer_voucher.id
                )
            )
            is None
        )
        outbound = db.scalar(
            select(InventoryTransaction).where(
                InventoryTransaction.voucher_id == transfer_voucher.id,
                InventoryTransaction.direction == StockDirection.OUT,
            )
        )
        assert outbound is not None
        cost_slices = list(
            db.scalars(
                select(FifoConsumption)
                .where(FifoConsumption.inventory_transaction_id == outbound.id)
                .order_by(FifoConsumption.unit_cost)
            )
        )
        assert [
            (row.quantity_consumed, row.unit_cost) for row in cost_slices
        ] == [
            (Decimal("5.0000"), Decimal("100.0000")),
            (Decimal("2.0000"), Decimal("150.0000")),
        ]
        retail_layers = list(
            db.scalars(
                select(StockLayer)
                .where(
                    StockLayer.company_id == company["id"],
                    StockLayer.item_id == item.json()["id"],
                    StockLayer.warehouse_id == retail["id"],
                )
                .order_by(StockLayer.unit_cost)
            )
        )
        assert [
            (row.remaining_qty, row.unit_cost) for row in retail_layers
        ] == [
            (Decimal("5.0000"), Decimal("100.0000")),
            (Decimal("2.0000"), Decimal("150.0000")),
        ]
        main_quantity = db.scalar(
            select(StockLayer.remaining_qty).where(
                StockLayer.company_id == company["id"],
                StockLayer.item_id == item.json()["id"],
                StockLayer.warehouse_id == main["id"],
                StockLayer.remaining_qty > 0,
            )
        )
        assert main_quantity == Decimal("3.0000")

    retail_summary = client.get(
        "/api/v1/reports/stock-summary",
        headers=headers,
        params={"warehouse_id": retail["id"]},
    )
    main_summary = client.get(
        "/api/v1/reports/stock-summary",
        headers=headers,
        params={"warehouse_id": main["id"]},
    )
    summary_after = client.get("/api/v1/reports/stock-summary", headers=headers)
    profit_after = client.get("/api/v1/reports/profit-loss", headers=headers)
    trial_balance_after = client.get(
        "/api/v1/reports/trial-balance", headers=headers
    )
    assert Decimal(retail_summary.json()["rows"][0]["closing_qty"]) == Decimal("7.0000")
    assert Decimal(retail_summary.json()["rows"][0]["closing_value"]) == Decimal("800.0000")
    assert Decimal(main_summary.json()["rows"][0]["closing_qty"]) == Decimal("3.0000")
    assert Decimal(main_summary.json()["rows"][0]["closing_value"]) == Decimal("450.0000")
    assert Decimal(summary_after.json()["total_closing_value"]) == initial_value
    assert profit_after.json() == profit_before.json()
    assert trial_balance_after.json() == trial_balance_before.json()

    insufficient_transfer = client.post(
        "/api/v1/inventory/transfers",
        headers=headers,
        json={
            "transfer_date": "2026-04-05",
            "item_id": item.json()["id"],
            "quantity": "4",
            "source_warehouse_id": main["id"],
            "destination_warehouse_id": retail["id"],
        },
    )
    assert insufficient_transfer.status_code == 422
    with SessionLocal() as db:
        transfer_vouchers = list(
            db.scalars(
                select(Voucher.id).where(
                    Voucher.company_id == company["id"],
                    Voucher.voucher_type == VoucherType.STOCK_TRANSFER,
                )
            )
        )
        assert transfer_vouchers == [UUID(transfer_data["voucher_id"])]

    filtered_layers = client.get(
        "/api/v1/inventory/stock-layers",
        headers=headers,
        params={"warehouse_id": retail["id"], "item_id": item.json()["id"]},
    )
    assert filtered_layers.status_code == 200
    assert len(filtered_layers.json()) == 2
    assert all(layer["warehouse_id"] == retail["id"] for layer in filtered_layers.json())

    retail_sale_after_transfer = client.post(
        "/api/v1/vouchers/sales",
        headers=headers,
        json={
            "voucher_date": "2026-04-05",
            "party_ledger_id": customer.json()["id"],
            "account_ledger_id": sales_ledger.json()["id"],
            "items": [
                {
                    "item_id": item.json()["id"],
                    "warehouse_id": retail["id"],
                    "quantity": "1",
                    "rate": "300",
                }
            ],
        },
    )
    assert retail_sale_after_transfer.status_code == 201
    with SessionLocal() as db:
        sale_line = db.scalar(
            select(VoucherItemLine).where(
                VoucherItemLine.voucher_id == retail_sale_after_transfer.json()["id"]
            )
        )
        assert sale_line is not None
        assert sale_line.warehouse_id == UUID(retail["id"])

    other_company = create_company(client, token, "Warehouse Other Company")
    other_default = client.get(
        "/api/v1/inventory/warehouses",
        headers=company_headers(token, other_company["id"]),
    ).json()[0]
    cross_company_transfer = client.post(
        "/api/v1/inventory/transfers",
        headers=headers,
        json={
            "transfer_date": "2026-04-05",
            "item_id": item.json()["id"],
            "quantity": "1",
            "source_warehouse_id": main["id"],
            "destination_warehouse_id": other_default["id"],
        },
    )
    assert cross_company_transfer.status_code == 404


def test_warehouse_default_switching_and_company_isolation(client):
    token = register(client, "warehouse-default@example.com")
    company = create_company(client, token, "Warehouse Default Company")
    headers = company_headers(token, company["id"])
    warehouses = client.get("/api/v1/inventory/warehouses", headers=headers).json()
    main = next(warehouse for warehouse in warehouses if warehouse["is_default"])
    retail_response = client.post(
        "/api/v1/inventory/warehouses",
        headers=headers,
        json={"name": "Default Test Retail", "code": "DTR"},
    )
    assert retail_response.status_code == 201
    retail = retail_response.json()
    set_default = client.patch(
        f"/api/v1/inventory/warehouses/{retail['id']}",
        headers=headers,
        json={"is_default": True},
    )
    assert set_default.status_code == 200, set_default.text
    main_after = client.get(
        "/api/v1/inventory/warehouses", headers=headers
    ).json()
    assert sum(warehouse["is_default"] for warehouse in main_after) == 1
    assert not next(row for row in main_after if row["id"] == main["id"])["is_default"]
    cannot_disable_last_default = client.patch(
        f"/api/v1/inventory/warehouses/{retail['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert cannot_disable_last_default.status_code == 422

    other_company = create_company(client, token, "Warehouse Default Other")
    other_warehouse = client.get(
        "/api/v1/inventory/warehouses",
        headers=company_headers(token, other_company["id"]),
    ).json()[0]
    cross_company_patch = client.patch(
        f"/api/v1/inventory/warehouses/{other_warehouse['id']}",
        headers=headers,
        json={"name": "Hijacked Warehouse"},
    )
    assert cross_company_patch.status_code == 404
