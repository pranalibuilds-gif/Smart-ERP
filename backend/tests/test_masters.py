from datetime import date
from decimal import Decimal

from sqlalchemy import select, update

from app.core.database import SessionLocal
from app.models.accounting import AccountGroup
from app.models.inventory import StockLayer
from app.models.user import User, UserRole


def register(client, email):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "secure-pass",
            "full_name": "Master Tester",
        },
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def company_payload(name):
    return {
        "name": name,
        "fy_start": "2026-04-01",
        "fy_end": "2027-03-31",
    }


def create_company(client, token, name):
    response = client.post(
        "/api/v1/companies",
        headers={"Authorization": f"Bearer {token}"},
        json=company_payload(name),
    )
    assert response.status_code == 201
    return response.json()


def headers(token, company_id):
    return {
        "Authorization": f"Bearer {token}",
        "X-Company-ID": company_id,
    }


def test_group_nature_and_company_parent_validation(client):
    token = register(client, "group-master@example.com")
    company = create_company(client, token, "Group Company")
    company_headers = headers(token, company["id"])
    assets = client.get("/api/v1/masters/groups", headers=company_headers).json()
    asset_group = next(group for group in assets if group["name"] == "Assets")

    mismatch = client.post(
        "/api/v1/masters/groups",
        headers=company_headers,
        json={
            "name": "Invalid Expense",
            "nature": "EXPENSE",
            "parent_id": asset_group["id"],
        },
    )
    assert mismatch.status_code == 422

    other_token = register(client, "other-group-master@example.com")
    other_company = create_company(client, other_token, "Other Group Company")
    cross_company_parent = client.post(
        "/api/v1/masters/groups",
        headers=headers(other_token, other_company["id"]),
        json={
            "name": "Foreign Parent",
            "nature": "ASSET",
            "parent_id": asset_group["id"],
        },
    )
    assert cross_company_parent.status_code == 404


def test_ledger_duplicate_scope_and_crud(client):
    token = register(client, "ledger-master@example.com")
    company_a = create_company(client, token, "Ledger Company A")
    company_b = create_company(client, token, "Ledger Company B")
    group_a = next(
        group
        for group in client.get(
            "/api/v1/masters/groups", headers=headers(token, company_a["id"])
        ).json()
        if group["name"] == "Bank Accounts"
    )
    group_b = next(
        group
        for group in client.get(
            "/api/v1/masters/groups", headers=headers(token, company_b["id"])
        ).json()
        if group["name"] == "Bank Accounts"
    )

    first = client.post(
        "/api/v1/masters/ledgers",
        headers=headers(token, company_a["id"]),
        json={"name": "Main Bank", "group_id": group_a["id"]},
    )
    assert first.status_code == 201
    duplicate = client.post(
        "/api/v1/masters/ledgers",
        headers=headers(token, company_a["id"]),
        json={"name": "main bank", "group_id": group_a["id"]},
    )
    assert duplicate.status_code == 409

    same_name_other_company = client.post(
        "/api/v1/masters/ledgers",
        headers=headers(token, company_b["id"]),
        json={"name": "Main Bank", "group_id": group_b["id"]},
    )
    assert same_name_other_company.status_code == 201

    updated = client.patch(
        f"/api/v1/masters/ledgers/{first.json()['id']}",
        headers=headers(token, company_a["id"]),
        json={"mobile": "1234567890"},
    )
    assert updated.status_code == 200
    assert updated.json()["mobile"] == "1234567890"


def test_opening_stock_creates_fifo_layer_and_aggregated_stock(client):
    token = register(client, "opening-stock@example.com")
    company = create_company(client, token, "Opening Stock Company")
    company_headers = headers(token, company["id"])

    unit = client.post(
        "/api/v1/masters/units",
        headers=company_headers,
        json={"name": "Piece", "symbol": "PCS"},
    )
    assert unit.status_code == 201
    stock_group = client.post(
        "/api/v1/masters/stock-groups",
        headers=company_headers,
        json={"name": "Electronics"},
    )
    assert stock_group.status_code == 201

    invalid = client.post(
        "/api/v1/masters/items",
        headers=company_headers,
        json={
            "name": "Zero Cost Item",
            "sku": "ZERO-1",
            "unit_id": unit.json()["id"],
            "opening_quantity": 1,
            "opening_rate": 0,
        },
    )
    assert invalid.status_code == 422

    created = client.post(
        "/api/v1/masters/items",
        headers=company_headers,
        json={
            "name": "Wireless Mouse",
            "sku": "MOUSE-1",
            "unit_id": unit.json()["id"],
            "stock_group_id": stock_group.json()["id"],
            "purchase_price": "250",
            "selling_price": "350",
            "opening_quantity": "10",
            "opening_rate": "250",
        },
    )
    assert created.status_code == 201
    assert Decimal(created.json()["current_stock"]) == Decimal("10.0000")

    with SessionLocal() as db:
        layer = db.scalar(
            select(StockLayer).where(StockLayer.item_id == created.json()["id"])
        )
        assert layer is not None
        assert layer.source_voucher_id is None
        assert layer.received_date == date(2026, 4, 1)
        assert layer.initial_qty == Decimal("10.0000")
        assert layer.unit_cost == Decimal("250.0000")

    listing = client.get("/api/v1/masters/items", headers=company_headers)
    assert listing.status_code == 200
    assert Decimal(listing.json()[0]["current_stock"]) == Decimal("10.0000")


def test_company_scoped_foreign_keys_and_sku_uniqueness(client):
    token_a = register(client, "tenant-a@example.com")
    token_b = register(client, "tenant-b@example.com")
    company_a = create_company(client, token_a, "Tenant A")
    company_b = create_company(client, token_b, "Tenant B")
    headers_a = headers(token_a, company_a["id"])
    headers_b = headers(token_b, company_b["id"])

    unit_a = client.post(
        "/api/v1/masters/units",
        headers=headers_a,
        json={"name": "Piece", "symbol": "PCS"},
    )
    assert unit_a.status_code == 201
    group_a = next(
        group
        for group in client.get("/api/v1/masters/groups", headers=headers_a).json()
        if group["name"] == "Bank Accounts"
    )

    foreign_unit = client.post(
        "/api/v1/masters/items",
        headers=headers_b,
        json={
            "name": "Foreign Unit Item",
            "sku": "FOREIGN-1",
            "unit_id": unit_a.json()["id"],
        },
    )
    assert foreign_unit.status_code == 404

    foreign_ledger_group = client.post(
        "/api/v1/masters/ledgers",
        headers=headers_b,
        json={"name": "Foreign Ledger", "group_id": group_a["id"]},
    )
    assert foreign_ledger_group.status_code == 404

    unit_b = client.post(
        "/api/v1/masters/units",
        headers=headers_b,
        json={"name": "Piece", "symbol": "PCS"},
    )
    assert unit_b.status_code == 201
    first = client.post(
        "/api/v1/masters/items",
        headers=headers_b,
        json={"name": "Item One", "sku": "SHARED-SKU", "unit_id": unit_b.json()["id"]},
    )
    assert first.status_code == 201

    duplicate = client.post(
        "/api/v1/masters/items",
        headers=headers_b,
        json={"name": "Item Two", "sku": "shared-sku", "unit_id": unit_b.json()["id"]},
    )
    assert duplicate.status_code == 409


def test_admin_soft_delete_protects_ledgers_and_stock(client):
    token = register(client, "master-admin@example.com")
    with SessionLocal() as db:
        db.execute(
            update(User)
            .where(User.email == "master-admin@example.com")
            .values(role=UserRole.ADMIN)
        )
        db.commit()

    company = create_company(client, token, "Master Deletion Company")
    company_headers = headers(token, company["id"])
    assets = client.get(
        "/api/v1/masters/groups", headers=company_headers
    ).json()
    cash_group = next(group for group in assets if group["name"] == "Cash-in-Hand")

    opening_ledger = client.post(
        "/api/v1/masters/ledgers",
        headers=company_headers,
        json={
            "name": "Opening Bank",
            "group_id": cash_group["id"],
            "opening_balance": "100",
        },
    )
    assert opening_ledger.status_code == 201
    blocked_ledger_delete = client.delete(
        f"/api/v1/masters/ledgers/{opening_ledger.json()['id']}",
        headers=company_headers,
    )
    assert blocked_ledger_delete.status_code == 409

    unit = client.post(
        "/api/v1/masters/units",
        headers=company_headers,
        json={"name": "Piece", "symbol": "PCS"},
    )
    item = client.post(
        "/api/v1/masters/items",
        headers=company_headers,
        json={
            "name": "Tracked Stock",
            "sku": "TRACK-1",
            "unit_id": unit.json()["id"],
            "opening_quantity": 1,
            "opening_rate": 10,
        },
    )
    assert item.status_code == 201
    blocked_item_delete = client.delete(
        f"/api/v1/masters/items/{item.json()['id']}",
        headers=company_headers,
    )
    assert blocked_item_delete.status_code == 409


def test_operator_cannot_deactivate_masters(client):
    token = register(client, "master-operator@example.com")
    company = create_company(client, token, "Operator Masters Company")
    company_headers = headers(token, company["id"])
    groups = client.get("/api/v1/masters/groups", headers=company_headers).json()
    cash_group = next(group for group in groups if group["name"] == "Cash-in-Hand")
    ledger = client.post(
        "/api/v1/masters/ledgers",
        headers=company_headers,
        json={"name": "Unused Ledger", "group_id": cash_group["id"]},
    )
    assert ledger.status_code == 201

    response = client.delete(
        f"/api/v1/masters/ledgers/{ledger.json()['id']}",
        headers=company_headers,
    )
    assert response.status_code == 403
