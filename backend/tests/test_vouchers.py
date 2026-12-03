from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from sqlalchemy import select, update

from app.core.database import SessionLocal
from app.models.audit import AuditLog
from app.models.inventory import StockLayer
from app.models.user import User, UserRole
from app.models.voucher import Voucher
from app.schemas.vouchers import AccountingVoucherCreate
from app.services.voucher_service import post_accounting_voucher


def register(client, email):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "secure-pass",
            "full_name": "Voucher Tester",
        },
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def headers(token, company_id):
    return {
        "Authorization": f"Bearer {token}",
        "X-Company-ID": str(company_id),
    }


def create_workspace(client, email, *, opening_quantity="10", opening_rate="100"):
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
    request_headers = headers(token, company["id"])
    groups = {
        group["name"]: group["id"]
        for group in client.get(
            "/api/v1/masters/groups", headers=request_headers
        ).json()
    }

    def create_ledger(name, group_name):
        response = client.post(
            "/api/v1/masters/ledgers",
            headers=request_headers,
            json={"name": name, "group_id": groups[group_name]},
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    ledgers = {
        "cash": next(
            ledger["id"]
            for ledger in client.get(
                "/api/v1/masters/ledgers", headers=request_headers
            ).json()
            if ledger["name"] == "Cash"
        ),
        "customer": create_ledger("Customer", "Sundry Debtors"),
        "supplier": create_ledger("Supplier", "Sundry Creditors"),
        "sales": create_ledger("Sales", "Sales Accounts"),
        "purchase": create_ledger("Purchases", "Purchase Accounts"),
        "tax": create_ledger("Tax Payable", "Duties & Taxes"),
        "bank": create_ledger("Bank", "Bank Accounts"),
        "expense": create_ledger("Direct Expense", "Direct Expenses"),
        "capital": create_ledger("Capital", "Liabilities"),
        "inventory": create_ledger("Inventory Asset", "Assets"),
    }
    unit_response = client.post(
        "/api/v1/masters/units",
        headers=request_headers,
        json={"name": "Piece", "symbol": "PCS"},
    )
    assert unit_response.status_code == 201
    item_response = client.post(
        "/api/v1/masters/items",
        headers=request_headers,
        json={
            "name": "Trading Item",
            "sku": f"SKU-{email}",
            "unit_id": unit_response.json()["id"],
            "purchase_price": "100",
            "selling_price": "300",
            "tax_percent": "10",
            "opening_quantity": opening_quantity,
            "opening_rate": opening_rate,
        },
    )
    assert item_response.status_code == 201, item_response.text
    return {
        "token": token,
        "company": company,
        "headers": request_headers,
        "groups": groups,
        "ledgers": ledgers,
        "item": item_response.json(),
        "email": email,
    }


def assert_balanced(voucher):
    debit = sum(Decimal(entry["debit_amount"]) for entry in voucher["entries"])
    credit = sum(Decimal(entry["credit_amount"]) for entry in voucher["entries"])
    assert debit == credit


def post_item_voucher(client, workspace, endpoint, body):
    return client.post(
        f"/api/v1/vouchers/{endpoint}",
        headers=workspace["headers"],
        json=body,
    )


def test_complete_trading_cycle_posts_balanced_vouchers(client):
    workspace = create_workspace(client, "trading-cycle@example.com")
    item_id = workspace["item"]["id"]
    ledgers = workspace["ledgers"]

    purchase = post_item_voucher(
        client,
        workspace,
        "purchases",
        {
            "voucher_date": "2026-04-02",
            "party_ledger_id": ledgers["supplier"],
            "account_ledger_id": ledgers["purchase"],
            "tax_ledger_id": ledgers["tax"],
            "items": [
                {
                    "item_id": item_id,
                    "quantity": "10",
                    "rate": "200",
                    "tax_percent": "10",
                }
            ],
        },
    )
    assert purchase.status_code == 201, purchase.text
    purchase_data = purchase.json()
    assert purchase_data["voucher_number"] == "PUR-0001"
    assert Decimal(purchase_data["total_amount"]) == Decimal("2200.0000")
    assert_balanced(purchase_data)

    sale = post_item_voucher(
        client,
        workspace,
        "sales",
        {
            "voucher_date": "2026-04-03",
            "party_ledger_id": ledgers["customer"],
            "account_ledger_id": ledgers["sales"],
            "tax_ledger_id": ledgers["tax"],
            "items": [
                {
                    "item_id": item_id,
                    "quantity": "5",
                    "rate": "300",
                    "tax_percent": "10",
                }
            ],
        },
    )
    assert sale.status_code == 201, sale.text
    sale_data = sale.json()
    assert sale_data["voucher_number"] == "SAL-0001"
    assert Decimal(sale_data["total_amount"]) == Decimal("1650.0000")
    assert_balanced(sale_data)
    assert len(sale_data["entries"]) == 3

    accounting_vouchers = [
        {
            "voucher_type": "RECEIPT",
            "voucher_date": "2026-04-04",
            "entries": [
                {"ledger_id": ledgers["cash"], "debit_amount": "1650"},
                {"ledger_id": ledgers["customer"], "credit_amount": "1650"},
            ],
        },
        {
            "voucher_type": "PAYMENT",
            "voucher_date": "2026-04-05",
            "entries": [
                {"ledger_id": ledgers["supplier"], "debit_amount": "2200"},
                {"ledger_id": ledgers["cash"], "credit_amount": "2200"},
            ],
        },
        {
            "voucher_type": "CONTRA",
            "voucher_date": "2026-04-06",
            "entries": [
                {"ledger_id": ledgers["bank"], "debit_amount": "500"},
                {"ledger_id": ledgers["cash"], "credit_amount": "500"},
            ],
        },
        {
            "voucher_type": "JOURNAL",
            "voucher_date": "2026-04-07",
            "entries": [
                {"ledger_id": ledgers["expense"], "debit_amount": "25"},
                {"ledger_id": ledgers["capital"], "credit_amount": "25"},
            ],
        },
    ]
    for payload in accounting_vouchers:
        response = client.post(
            "/api/v1/vouchers/accounting",
            headers=workspace["headers"],
            json=payload,
        )
        assert response.status_code == 201, response.text
        assert_balanced(response.json())

    with SessionLocal() as db:
        logs = db.scalars(
            select(AuditLog).where(AuditLog.company_id == workspace["company"]["id"])
        ).all()
        assert len(logs) == 6
        stock = db.scalar(
            select(StockLayer.remaining_qty).where(
                StockLayer.item_id == item_id,
                StockLayer.source_voucher_id.is_(None),
            )
        )
        assert stock == Decimal("5.0000")


def test_fy_and_cross_company_references_are_rejected(client):
    first = create_workspace(client, "voucher-tenant-a@example.com")
    second = create_workspace(
        client,
        "voucher-tenant-b@example.com",
        opening_quantity="0",
        opening_rate="0",
    )
    foreign_ledger = post_item_voucher(
        client,
        second,
        "sales",
        {
            "voucher_date": "2026-04-02",
            "party_ledger_id": first["ledgers"]["customer"],
            "account_ledger_id": second["ledgers"]["sales"],
            "items": [
                {
                    "item_id": second["item"]["id"],
                    "quantity": "1",
                    "rate": "10",
                }
            ],
        },
    )
    assert foreign_ledger.status_code == 404

    foreign_item = post_item_voucher(
        client,
        second,
        "sales",
        {
            "voucher_date": "2026-04-02",
            "party_ledger_id": second["ledgers"]["customer"],
            "account_ledger_id": second["ledgers"]["sales"],
            "items": [
                {
                    "item_id": first["item"]["id"],
                    "quantity": "1",
                    "rate": "10",
                }
            ],
        },
    )
    assert foreign_item.status_code == 404

    outside_fy = post_item_voucher(
        client,
        second,
        "purchases",
        {
            "voucher_date": "2025-03-31",
            "party_ledger_id": second["ledgers"]["supplier"],
            "account_ledger_id": second["ledgers"]["purchase"],
            "items": [
                {
                    "item_id": second["item"]["id"],
                    "quantity": "1",
                    "rate": "10",
                }
            ],
        },
    )
    assert outside_fy.status_code == 422

    with SessionLocal() as db:
        assert db.scalar(
            select(Voucher.id).where(Voucher.company_id == second["company"]["id"])
        ) is None


def test_contra_rejects_non_cash_bank_ledgers_and_zero_or_two_sided_lines(client):
    workspace = create_workspace(client, "voucher-contra@example.com")
    response = client.post(
        "/api/v1/vouchers/accounting",
        headers=workspace["headers"],
        json={
            "voucher_type": "CONTRA",
            "voucher_date": "2026-04-02",
            "entries": [
                {"ledger_id": workspace["ledgers"]["sales"], "debit_amount": "10"},
                {"ledger_id": workspace["ledgers"]["cash"], "credit_amount": "10"},
            ],
        },
    )
    assert response.status_code == 422

    invalid_entry = client.post(
        "/api/v1/vouchers/accounting",
        headers=workspace["headers"],
        json={
            "voucher_type": "JOURNAL",
            "voucher_date": "2026-04-02",
            "entries": [
                {
                    "ledger_id": workspace["ledgers"]["cash"],
                    "debit_amount": "10",
                    "credit_amount": "10",
                },
                {"ledger_id": workspace["ledgers"]["capital"], "credit_amount": "10"},
            ],
        },
    )
    assert invalid_entry.status_code == 422


def test_credit_note_restores_fifo_and_debit_note_blocks_consumed_purchase(client):
    workspace = create_workspace(client, "voucher-notes@example.com")
    ledgers = workspace["ledgers"]
    item_id = workspace["item"]["id"]
    purchase = post_item_voucher(
        client,
        workspace,
        "purchases",
        {
            "voucher_date": "2026-04-02",
            "party_ledger_id": ledgers["supplier"],
            "account_ledger_id": ledgers["purchase"],
            "tax_ledger_id": ledgers["tax"],
            "items": [
                {
                    "item_id": item_id,
                    "quantity": "10",
                    "rate": "200",
                    "tax_percent": "10",
                }
            ],
        },
    )
    assert purchase.status_code == 201, purchase.text
    sale = post_item_voucher(
        client,
        workspace,
        "sales",
        {
            "voucher_date": "2026-04-03",
            "party_ledger_id": ledgers["customer"],
            "account_ledger_id": ledgers["sales"],
            "tax_ledger_id": ledgers["tax"],
            "items": [
                {
                    "item_id": item_id,
                    "quantity": "12",
                    "rate": "300",
                    "tax_percent": "10",
                }
            ],
        },
    )
    assert sale.status_code == 201, sale.text
    source_line_id = sale.json()["items"][0]["id"]

    predated_credit_note = client.post(
        "/api/v1/vouchers/credit-notes",
        headers=workspace["headers"],
        json={
            "original_voucher_id": sale.json()["id"],
            "voucher_date": "2026-04-02",
            "items": [{"item_id": item_id, "quantity": "1"}],
        },
    )
    assert predated_credit_note.status_code == 422

    debit_note = client.post(
        "/api/v1/vouchers/debit-notes",
        headers=workspace["headers"],
        json={
            "original_voucher_id": purchase.json()["id"],
            "voucher_date": "2026-04-04",
            "items": [{"item_id": item_id, "quantity": "9"}],
        },
    )
    assert debit_note.status_code == 422
    assert "already been sold" in debit_note.json()["detail"]

    credit_note = client.post(
        "/api/v1/vouchers/credit-notes",
        headers=workspace["headers"],
        json={
            "original_voucher_id": sale.json()["id"],
            "voucher_date": "2026-04-04",
            "items": [{"item_id": item_id, "quantity": "2"}],
        },
    )
    assert credit_note.status_code == 201, credit_note.text
    assert credit_note.json()["items"][0]["original_item_line_id"] == source_line_id
    assert Decimal(credit_note.json()["total_amount"]) == Decimal("660.0000")
    assert_balanced(credit_note.json())

    too_many = client.post(
        "/api/v1/vouchers/credit-notes",
        headers=workspace["headers"],
        json={
            "original_voucher_id": sale.json()["id"],
            "voucher_date": "2026-04-05",
            "items": [{"item_id": item_id, "quantity": "11"}],
        },
    )
    assert too_many.status_code == 422

    valid_debit_note = client.post(
        "/api/v1/vouchers/debit-notes",
        headers=workspace["headers"],
        json={
            "original_voucher_id": purchase.json()["id"],
            "voucher_date": "2026-04-06",
            "items": [{"item_id": item_id, "quantity": "10"}],
        },
    )
    assert valid_debit_note.status_code == 201, valid_debit_note.text
    assert valid_debit_note.json()["items"][0]["original_item_line_id"] == (
        purchase.json()["items"][0]["id"]
    )
    assert_balanced(valid_debit_note.json())

    with SessionLocal() as db:
        layers = list(
            db.scalars(
                select(StockLayer)
                .where(StockLayer.item_id == item_id)
                .order_by(StockLayer.received_date)
            )
        )
        assert [layer.remaining_qty for layer in layers] == [
            Decimal("0.0000"),
            Decimal("0.0000"),
        ]


def test_partial_returns_reconcile_to_original_line_tax_and_value(client):
    workspace = create_workspace(
        client,
        "voucher-partial-rounding@example.com",
        opening_quantity="3",
        opening_rate="100",
    )
    sale = post_item_voucher(
        client,
        workspace,
        "sales",
        {
            "voucher_date": "2026-04-02",
            "party_ledger_id": workspace["ledgers"]["customer"],
            "account_ledger_id": workspace["ledgers"]["sales"],
            "tax_ledger_id": workspace["ledgers"]["tax"],
            "items": [
                {
                    "item_id": workspace["item"]["id"],
                    "quantity": "3",
                    "rate": "0.3333",
                    "tax_percent": "0.5",
                }
            ],
        },
    )
    assert sale.status_code == 201, sale.text
    source_line = sale.json()["items"][0]
    notes = []
    for day in ("2026-04-03", "2026-04-04", "2026-04-05"):
        response = client.post(
            "/api/v1/vouchers/credit-notes",
            headers=workspace["headers"],
            json={
                "original_voucher_id": sale.json()["id"],
                "voucher_date": day,
                "items": [{"item_id": workspace["item"]["id"], "quantity": "1"}],
            },
        )
        assert response.status_code == 201, response.text
        notes.append(response.json()["items"][0])

    assert sum(Decimal(line["tax_amount"]) for line in notes) == Decimal(
        source_line["tax_amount"]
    )
    assert sum(Decimal(line["line_total"]) for line in notes) == Decimal(
        source_line["line_total"]
    )


def test_admin_reversal_inverts_entries_restores_stock_and_blocks_repeat(client):
    workspace = create_workspace(client, "voucher-admin-reverse@example.com")
    with SessionLocal() as db:
        db.execute(
            update(User)
            .where(User.email == workspace["email"])
            .values(role=UserRole.ADMIN)
        )
        db.commit()
    sale = post_item_voucher(
        client,
        workspace,
        "sales",
        {
            "voucher_date": "2026-04-02",
            "party_ledger_id": workspace["ledgers"]["customer"],
            "account_ledger_id": workspace["ledgers"]["sales"],
            "items": [
                {
                    "item_id": workspace["item"]["id"],
                    "quantity": "5",
                    "rate": "300",
                    "tax_percent": "0",
                }
            ],
        },
    )
    assert sale.status_code == 201, sale.text
    original = sale.json()

    reversed_response = client.post(
        f"/api/v1/vouchers/{original['id']}/reverse",
        headers=workspace["headers"],
        json={"reason": "Entered in error"},
    )
    assert reversed_response.status_code == 200, reversed_response.text
    reversal = reversed_response.json()
    assert reversal["voucher_type"] == "SALES"
    assert reversal["original_voucher_id"] == original["id"]
    assert_balanced(reversal)
    assert {
        entry["ledger_id"]: (entry["debit_amount"], entry["credit_amount"])
        for entry in reversal["entries"]
    } == {
        entry["ledger_id"]: (entry["credit_amount"], entry["debit_amount"])
        for entry in original["entries"]
    }

    original_detail = client.get(
        f"/api/v1/vouchers/{original['id']}",
        headers=workspace["headers"],
    )
    assert original_detail.json()["is_reversed"] is True
    with SessionLocal() as db:
        layer = db.scalar(
            select(StockLayer).where(
                StockLayer.item_id == workspace["item"]["id"]
            )
        )
        assert layer.remaining_qty == Decimal("10.0000")
        reverse_log = db.scalar(
            select(AuditLog).where(
                AuditLog.entity_id == reversal["id"],
                AuditLog.action == "voucher.reversed",
            )
        )
        assert reverse_log is not None

    repeated = client.post(
        f"/api/v1/vouchers/{original['id']}/reverse",
        headers=workspace["headers"],
        json={},
    )
    assert repeated.status_code == 422
    reverse_of_reverse = client.post(
        f"/api/v1/vouchers/{reversal['id']}/reverse",
        headers=workspace["headers"],
        json={},
    )
    assert reverse_of_reverse.status_code == 422

    purchase = post_item_voucher(
        client,
        workspace,
        "purchases",
        {
            "voucher_date": "2026-04-03",
            "party_ledger_id": workspace["ledgers"]["supplier"],
            "account_ledger_id": workspace["ledgers"]["purchase"],
            "items": [
                {
                    "item_id": workspace["item"]["id"],
                    "quantity": "2",
                    "rate": "100",
                    "tax_percent": "0",
                }
            ],
        },
    )
    assert purchase.status_code == 201, purchase.text
    purchase_reversal = client.post(
        f"/api/v1/vouchers/{purchase.json()['id']}/reverse",
        headers=workspace["headers"],
        json={"reason": "Supplier bill duplicated"},
    )
    assert purchase_reversal.status_code == 200, purchase_reversal.text
    assert_balanced(purchase_reversal.json())
    with SessionLocal() as db:
        assert db.scalar(
            select(StockLayer.remaining_qty).where(
                StockLayer.item_id == workspace["item"]["id"],
                StockLayer.source_voucher_id == purchase.json()["id"],
            )
        ) == Decimal("0.0000")


def test_operator_cannot_reverse_own_company_voucher(client):
    workspace = create_workspace(client, "voucher-operator-reverse@example.com")
    response = client.post(
        "/api/v1/vouchers/accounting",
        headers=workspace["headers"],
        json={
            "voucher_type": "JOURNAL",
            "voucher_date": "2026-04-02",
            "entries": [
                {"ledger_id": workspace["ledgers"]["cash"], "debit_amount": "10"},
                {"ledger_id": workspace["ledgers"]["capital"], "credit_amount": "10"},
            ],
        },
    )
    assert response.status_code == 201, response.text
    reversed_response = client.post(
        f"/api/v1/vouchers/{response.json()['id']}/reverse",
        headers=workspace["headers"],
        json={},
    )
    assert reversed_response.status_code == 403


def test_company_row_lock_serializes_voucher_number_generation(client):
    workspace = create_workspace(
        client,
        "voucher-sequence-race@example.com",
        opening_quantity="0",
        opening_rate="0",
    )
    user_id = workspace["company"]["owner_id"]

    def post_journal(_):
        payload = AccountingVoucherCreate.model_validate(
            {
                "voucher_type": "JOURNAL",
                "voucher_date": "2026-04-02",
                "entries": [
                    {
                        "ledger_id": workspace["ledgers"]["cash"],
                        "debit_amount": "1",
                    },
                    {
                        "ledger_id": workspace["ledgers"]["capital"],
                        "credit_amount": "1",
                    },
                ],
            }
        )
        with SessionLocal() as db:
            result = post_accounting_voucher(
                db,
                company_id=workspace["company"]["id"],
                user_id=user_id,
                payload=payload,
            )
            return result["voucher_number"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        numbers = list(executor.map(post_journal, range(2)))
    assert sorted(numbers) == ["JRN-0001", "JRN-0002"]
