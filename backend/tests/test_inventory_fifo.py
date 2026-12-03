from datetime import date
from decimal import Decimal
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.exceptions import (
    BusinessRuleError,
    InsufficientStockError,
    StockLayerLockedOrConsumedError,
)
from app.models.accounting import AccountGroup, Ledger
from app.models.company import Company
from app.models.inventory import (
    FifoConsumption,
    FifoRestoration,
    InventoryTransaction,
    StockLayer,
)
from app.models.user import User
from app.models.voucher import Voucher, VoucherEntry, VoucherType
from app.services.inventory_service import (
    get_item_fifo_valuation,
    record_stock_in,
    record_stock_out,
    restore_from_outward_transaction,
    reverse_inward_layer,
)


FY_START = date(2026, 4, 1)


def register(client, email):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "secure-pass",
            "full_name": "FIFO Tester",
        },
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def auth_headers(token, company_id):
    return {
        "Authorization": f"Bearer {token}",
        "X-Company-ID": company_id,
    }


def create_voucher(email, company_id, voucher_type, number, voucher_date):
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        assert user is not None
        voucher = Voucher(
            company_id=company_id,
            voucher_type=voucher_type,
            voucher_number=number,
            voucher_date=voucher_date,
            total_amount=0,
            created_by=user.id,
        )
        db.add(voucher)
        db.commit()
        db.refresh(voucher)
        return voucher.id


def create_fifo_fixture(client, email):
    token = register(client, email)
    company_response = client.post(
        "/api/v1/companies",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": f"{email} Company",
            "fy_start": "2026-04-01",
            "fy_end": "2027-03-31",
        },
    )
    assert company_response.status_code == 201
    company = company_response.json()
    headers = auth_headers(token, company["id"])
    unit_response = client.post(
        "/api/v1/masters/units",
        headers=headers,
        json={"name": "Piece", "symbol": "PCS"},
    )
    assert unit_response.status_code == 201
    item_response = client.post(
        "/api/v1/masters/items",
        headers=headers,
        json={
            "name": "FIFO Item",
            "sku": f"SKU-{email}",
            "unit_id": unit_response.json()["id"],
            "opening_quantity": "10",
            "opening_rate": "100",
        },
    )
    assert item_response.status_code == 201
    return token, company, item_response.json()


def add_purchase_layers(client, email, company, item):
    first_purchase = create_voucher(
        email,
        company["id"],
        VoucherType.PURCHASE,
        "PUR-1",
        date(2026, 4, 2),
    )
    second_purchase = create_voucher(
        email,
        company["id"],
        VoucherType.PURCHASE,
        "PUR-2",
        date(2026, 4, 3),
    )
    with SessionLocal() as db:
        first_tx = record_stock_in(
            db,
            company_id=company["id"],
            voucher_id=first_purchase,
            item_id=item["id"],
            received_date=date(2026, 4, 2),
            quantity=Decimal("20"),
            unit_cost=Decimal("120"),
        )
        second_tx = record_stock_in(
            db,
            company_id=company["id"],
            voucher_id=second_purchase,
            item_id=item["id"],
            received_date=date(2026, 4, 3),
            quantity=Decimal("15"),
            unit_cost=Decimal("150"),
        )
        db.commit()
        first_tx_id = first_tx.id
        second_tx_id = second_tx.id
    return first_purchase, second_purchase, first_tx_id, second_tx_id


def test_fifo_consumes_oldest_layers_and_values_closing_stock(client):
    email = "fifo-cost@example.com"
    _token, company, item = create_fifo_fixture(client, email)
    first_purchase, second_purchase, _first_tx, _second_tx = add_purchase_layers(
        client, email, company, item
    )
    sale = create_voucher(
        email,
        company["id"],
        VoucherType.SALES,
        "SALE-1",
        date(2026, 4, 4),
    )

    with SessionLocal() as db:
        transaction, fifo_cost = record_stock_out(
            db,
            company_id=company["id"],
            voucher_id=sale,
            item_id=item["id"],
            movement_date=date(2026, 4, 4),
            quantity=Decimal("25"),
        )
        db.commit()
        assert fifo_cost == Decimal("2800.0000")
        sale_tx_id = transaction.id

    with SessionLocal() as db:
        consumption = list(
            db.execute(
                select(FifoConsumption, StockLayer)
                .join(StockLayer, StockLayer.id == FifoConsumption.stock_layer_id)
                .where(FifoConsumption.inventory_transaction_id == sale_tx_id)
                .order_by(StockLayer.received_date)
            )
        )
        assert [
            (row.quantity_consumed, layer.unit_cost)
            for row, layer in consumption
        ] == [
            (Decimal("10.0000"), Decimal("100.0000")),
            (Decimal("15.0000"), Decimal("120.0000")),
        ]
        valuation = get_item_fifo_valuation(db, company_id=company["id"])
        assert len(valuation) == 1
        assert valuation[0]["quantity"] == Decimal("20.0000")
        assert valuation[0]["valuation"] == Decimal("2850.0000")

        layers = list(
            db.scalars(
                select(StockLayer)
                .where(StockLayer.source_voucher_id.in_([first_purchase, second_purchase]))
                .order_by(StockLayer.received_date)
            )
        )
        assert [layer.remaining_qty for layer in layers] == [
            Decimal("5.0000"),
            Decimal("15.0000"),
        ]


def test_insufficient_stock_does_not_mutate_fifo_layers(client):
    email = "fifo-shortage@example.com"
    _token, company, item = create_fifo_fixture(client, email)
    sale = create_voucher(
        email,
        company["id"],
        VoucherType.SALES,
        "SALE-SHORT",
        date(2026, 4, 2),
    )

    with SessionLocal() as db:
        with pytest.raises(InsufficientStockError):
            record_stock_out(
                db,
                company_id=company["id"],
                voucher_id=sale,
                item_id=item["id"],
                movement_date=date(2026, 4, 2),
                quantity=Decimal("21"),
            )
        layers = list(
            db.scalars(
                select(StockLayer).where(StockLayer.item_id == item["id"])
            )
        )
        assert len(layers) == 1
        assert layers[0].remaining_qty == Decimal("10.0000")
        assert db.scalar(
            select(InventoryTransaction.id).where(
                InventoryTransaction.voucher_id == sale
            )
        ) is None


def test_concurrent_outflows_cannot_spend_the_same_stock(client):
    email = "fifo-concurrency@example.com"
    _token, company, item = create_fifo_fixture(client, email)
    vouchers = [
        create_voucher(
            email,
            company["id"],
            VoucherType.SALES,
            f"SALE-RACE-{index}",
            date(2026, 4, 2),
        )
        for index in range(2)
    ]
    barrier = Barrier(2)

    def sell(voucher_id):
        barrier.wait()
        with SessionLocal() as db:
            try:
                transaction, _ = record_stock_out(
                    db,
                    company_id=company["id"],
                    voucher_id=voucher_id,
                    item_id=item["id"],
                    movement_date=date(2026, 4, 2),
                    quantity=Decimal("7"),
                )
                db.commit()
                return ("posted", transaction.id)
            except InsufficientStockError:
                db.rollback()
                return ("rejected", None)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(sell, vouchers))

    assert sorted(result[0] for result in results) == ["posted", "rejected"]
    with SessionLocal() as db:
        remaining = db.scalar(
            select(StockLayer.remaining_qty).where(StockLayer.item_id == item["id"])
        )
        assert remaining == Decimal("3.0000")
        posted = db.scalars(
            select(InventoryTransaction).where(
                InventoryTransaction.voucher_id.in_(vouchers)
            )
        ).all()
        assert len(posted) == 1


def test_partial_return_restores_exact_layers_and_rejects_over_return(client):
    email = "fifo-restore@example.com"
    _token, company, item = create_fifo_fixture(client, email)
    add_purchase_layers(client, email, company, item)
    sale = create_voucher(
        email,
        company["id"],
        VoucherType.SALES,
        "SALE-RETURN",
        date(2026, 4, 4),
    )
    credit_note = create_voucher(
        email,
        company["id"],
        VoucherType.CREDIT_NOTE,
        "CN-1",
        date(2026, 4, 5),
    )
    with SessionLocal() as db:
        sale_tx, _ = record_stock_out(
            db,
            company_id=company["id"],
            voucher_id=sale,
            item_id=item["id"],
            movement_date=date(2026, 4, 4),
            quantity=Decimal("25"),
        )
        db.commit()
        sale_tx_id = sale_tx.id

    with SessionLocal() as db:
        restoration = restore_from_outward_transaction(
            db,
            company_id=company["id"],
            reversal_voucher_id=credit_note,
            original_out_tx_id=sale_tx_id,
            restore_qty=Decimal("12"),
        )
        db.commit()
        assert restoration.total_value == Decimal("1440.0000")
        assert restoration.reverses_transaction_id == sale_tx_id

    with SessionLocal() as db:
        valuation = get_item_fifo_valuation(db, company_id=company["id"])
        assert valuation[0]["quantity"] == Decimal("32.0000")
        assert valuation[0]["valuation"] == Decimal("4290.0000")
        restored = db.scalar(
            select(FifoRestoration).where(
                FifoRestoration.restoration_transaction_id == restoration.id
            )
        )
        assert restored is not None
        assert restored.quantity_restored == Decimal("12.0000")

        another_note = create_voucher(
            email,
            company["id"],
            VoucherType.CREDIT_NOTE,
            "CN-2",
            date(2026, 4, 6),
        )
        with pytest.raises(BusinessRuleError, match="exceeds unreturned quantity"):
            restore_from_outward_transaction(
                db,
                company_id=company["id"],
                reversal_voucher_id=another_note,
                original_out_tx_id=sale_tx_id,
                restore_qty=Decimal("14"),
            )


def test_purchase_return_is_blocked_after_layer_was_consumed(client):
    email = "fifo-purchase-return@example.com"
    _token, company, item = create_fifo_fixture(client, email)
    first_purchase, _second_purchase, first_tx, _second_tx = add_purchase_layers(
        client, email, company, item
    )
    sale = create_voucher(
        email,
        company["id"],
        VoucherType.SALES,
        "SALE-BLOCK-PURCHASE",
        date(2026, 4, 4),
    )
    debit_note = create_voucher(
        email,
        company["id"],
        VoucherType.DEBIT_NOTE,
        "DN-1",
        date(2026, 4, 5),
    )
    with SessionLocal() as db:
        record_stock_out(
            db,
            company_id=company["id"],
            voucher_id=sale,
            item_id=item["id"],
            movement_date=date(2026, 4, 4),
            quantity=Decimal("25"),
        )
        db.commit()

    with SessionLocal() as db:
        with pytest.raises(StockLayerLockedOrConsumedError):
            reverse_inward_layer(
                db,
                company_id=company["id"],
                reversal_voucher_id=debit_note,
                original_in_tx_id=first_tx,
            )
        layer = db.scalar(
            select(StockLayer).where(
                StockLayer.source_voucher_id == first_purchase
            )
        )
        assert layer is not None
        assert layer.remaining_qty == Decimal("5.0000")


def test_adjustment_api_creates_balanced_voucher_and_fifo_outflow(client):
    email = "fifo-adjustment@example.com"
    token, company, item = create_fifo_fixture(client, email)
    headers = auth_headers(token, company["id"])

    with SessionLocal() as db:
        asset_group = db.scalar(
            select(AccountGroup).where(
                AccountGroup.company_id == company["id"],
                AccountGroup.name == "Assets",
            )
        )
        expense_group = db.scalar(
            select(AccountGroup).where(
                AccountGroup.company_id == company["id"],
                AccountGroup.name == "Expenses",
            )
        )
        assert asset_group is not None
        assert expense_group is not None
        inventory_ledger = Ledger(
            company_id=company["id"],
            group_id=asset_group.id,
            name="Inventory Asset",
        )
        expense_ledger = Ledger(
            company_id=company["id"],
            group_id=expense_group.id,
            name="Stock Loss",
        )
        db.add_all([inventory_ledger, expense_ledger])
        db.commit()
        inventory_ledger_id = inventory_ledger.id
        expense_ledger_id = expense_ledger.id

    response = client.post(
        "/api/v1/inventory/adjustments",
        headers=headers,
        json={
            "voucher_number": "ADJ-1",
            "voucher_date": "2026-04-02",
            "item_id": item["id"],
            "quantity": "2",
            "expense_ledger_id": str(expense_ledger_id),
            "inventory_ledger_id": str(inventory_ledger_id),
            "narration": "Damaged stock",
        },
    )
    assert response.status_code == 201
    result = response.json()
    assert Decimal(result["total_value"]) == Decimal("200.0000")

    with SessionLocal() as db:
        voucher = db.get(Voucher, result["voucher_id"])
        assert voucher is not None
        assert voucher.voucher_type == VoucherType.JOURNAL
        entries = list(
            db.scalars(
                select(VoucherEntry).where(
                    VoucherEntry.voucher_id == voucher.id
                )
            )
        )
        assert sum(entry.debit_amount for entry in entries) == sum(
            entry.credit_amount for entry in entries
        ) == Decimal("200.0000")
        layers = list(
            db.scalars(select(StockLayer).where(StockLayer.item_id == item["id"]))
        )
        assert layers[0].remaining_qty == Decimal("8.0000")

    layers_response = client.get(
        "/api/v1/inventory/stock-layers",
        headers=headers,
    )
    assert layers_response.status_code == 200
    assert layers_response.json()[0]["remaining_qty"] == "8.0000"
    movements_response = client.get(
        "/api/v1/inventory/movements?start_date=2026-04-02&end_date=2026-04-02",
        headers=headers,
    )
    assert movements_response.status_code == 200
    assert len(movements_response.json()) == 1
    valuation_response = client.get(
        "/api/v1/inventory/valuation",
        headers=headers,
    )
    assert valuation_response.status_code == 200
    assert valuation_response.json()[0]["valuation"] == "800.0000"
