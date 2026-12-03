from decimal import Decimal
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select

from app.core.database import SessionLocal
from app.main import app
from app.models.accounting import BalanceType, Ledger
from app.models.user import User, UserRole
from app.schemas.reports import ReportType
from app.services.email_service import MockEmailService, get_email_service


def create_workspace(
    client: TestClient,
    email: str,
    *,
    opening_quantity: str = "10",
    opening_rate: str = "500",
):
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "secure-pass",
            "full_name": "Reports Tester",
        },
    )
    assert registration.status_code == 200
    token = registration.json()["access_token"]
    company_response = client.post(
        "/api/v1/companies",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Report Company",
            "fy_start": "2026-04-01",
            "fy_end": "2027-03-31",
        },
    )
    assert company_response.status_code == 201
    company = company_response.json()
    request_headers = {
        "Authorization": f"Bearer {token}",
        "X-Company-ID": company["id"],
    }
    groups = {
        group["name"]: group["id"]
        for group in client.get(
            "/api/v1/masters/groups", headers=request_headers
        ).json()
    }
    cash = next(
        ledger
        for ledger in client.get(
            "/api/v1/masters/ledgers", headers=request_headers
        ).json()
        if ledger["name"] == "Cash"
    )

    def create_ledger(name, group, opening_balance="0", balance_type="DR"):
        response = client.post(
            "/api/v1/masters/ledgers",
            headers=request_headers,
            json={
                "name": name,
                "group_id": groups[group],
                "opening_balance": opening_balance,
                "opening_balance_type": balance_type,
            },
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    ledgers = {
        "cash": cash["id"],
        "customer": create_ledger("Customer", "Sundry Debtors"),
        "supplier": create_ledger("Supplier", "Sundry Creditors"),
        "sales": create_ledger("Sales", "Sales Accounts"),
        "purchase": create_ledger("Purchases", "Purchase Accounts"),
        "tax": create_ledger("Tax Payable", "Duties & Taxes"),
        "rent": create_ledger("Rent", "Direct Expenses"),
        "capital": create_ledger(
            "Capital", "Liabilities", "105000", "CR"
        ),
    }
    with SessionLocal() as db:
        cash_row = db.get(Ledger, ledgers["cash"])
        cash_row.opening_balance = Decimal("100000")
        cash_row.opening_balance_type = BalanceType.DR
        db.commit()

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
            "name": "Opening Stock Item",
            "sku": "REPORT-SKU-001",
            "unit_id": unit_response.json()["id"],
            "purchase_price": "500",
            "selling_price": "800",
            "tax_percent": "18",
            "reorder_level": "16",
            "opening_quantity": opening_quantity,
            "opening_rate": opening_rate,
        },
    )
    assert item_response.status_code == 201, item_response.text
    return {
        "company": company,
        "headers": request_headers,
        "ledgers": ledgers,
        "item": item_response.json(),
        "token": token,
        "email": email,
    }


def post_item(client, workspace, kind, body):
    return client.post(
        f"/api/v1/vouchers/{kind}",
        headers=workspace["headers"],
        json=body,
    )


def build_business_scenario(client, workspace):
    ledgers = workspace["ledgers"]
    item_id = workspace["item"]["id"]
    purchase = post_item(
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
                    "quantity": "20",
                    "rate": "550",
                    "tax_percent": "18",
                }
            ],
        },
    )
    assert purchase.status_code == 201, purchase.text
    sale = post_item(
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
                    "quantity": "15",
                    "rate": "800",
                    "tax_percent": "18",
                }
            ],
        },
    )
    assert sale.status_code == 201, sale.text
    payment = client.post(
        "/api/v1/vouchers/accounting",
        headers=workspace["headers"],
        json={
            "voucher_type": "PAYMENT",
            "voucher_date": "2026-04-04",
            "entries": [
                {"ledger_id": ledgers["rent"], "debit_amount": "2000"},
                {"ledger_id": ledgers["cash"], "credit_amount": "2000"},
            ],
        },
    )
    assert payment.status_code == 201, payment.text
    receipt = client.post(
        "/api/v1/vouchers/accounting",
        headers=workspace["headers"],
        json={
            "voucher_type": "RECEIPT",
            "voucher_date": "2026-04-05",
            "entries": [
                {"ledger_id": ledgers["cash"], "debit_amount": "10000"},
                {"ledger_id": ledgers["customer"], "credit_amount": "10000"},
            ],
        },
    )
    assert receipt.status_code == 201, receipt.text
    return purchase.json(), sale.json(), payment.json(), receipt.json()


def test_financial_reports_reconcile_and_historical_stock_is_point_in_time(client):
    workspace = create_workspace(client, "reports-reconcile@example.com")
    purchase, sale, _payment, _receipt = build_business_scenario(client, workspace)

    trial_balance = client.get(
        "/api/v1/reports/trial-balance",
        headers=workspace["headers"],
    )
    assert trial_balance.status_code == 200, trial_balance.text
    trial_data = trial_balance.json()
    assert trial_data["is_balanced"] is True
    assert Decimal(trial_data["total_debit"]) == Decimal("130160.0000")
    assert Decimal(trial_data["total_credit"]) == Decimal("130160.0000")
    assert any(row["ledger_name"] == "Opening Stock" for row in trial_data["rows"])

    profit_and_loss = client.get(
        "/api/v1/reports/profit-loss",
        headers=workspace["headers"],
    )
    assert profit_and_loss.status_code == 200, profit_and_loss.text
    profit_data = profit_and_loss.json()
    assert Decimal(profit_data["opening_stock"]) == Decimal("5000.0000")
    assert Decimal(profit_data["closing_stock"]) == Decimal("8250.0000")
    assert Decimal(profit_data["purchase_total"]) == Decimal("11000.0000")
    assert Decimal(profit_data["gross_profit"]) == Decimal("4250.0000")
    assert Decimal(profit_data["net_profit"]) == Decimal("2250.0000")
    assert Decimal(profit_data["net_loss"]) == Decimal("0.0000")

    balance_sheet = client.get(
        "/api/v1/reports/balance-sheet",
        headers=workspace["headers"],
    )
    assert balance_sheet.status_code == 200, balance_sheet.text
    balance_data = balance_sheet.json()
    assert balance_data["is_balanced"] is True
    assert Decimal(balance_data["total_assets"]) == Decimal("120410.0000")
    assert Decimal(balance_data["total_liabilities_and_equity"]) == Decimal(
        "120410.0000"
    )
    assert Decimal(balance_data["opening_balance_difference"]) == Decimal("0.0000")

    stock_summary = client.get(
        "/api/v1/reports/stock-summary",
        headers=workspace["headers"],
    )
    assert stock_summary.status_code == 200, stock_summary.text
    stock_data = stock_summary.json()
    item_row = next(
        row for row in stock_data["rows"] if row["item_id"] == workspace["item"]["id"]
    )
    assert Decimal(item_row["opening_qty"]) == Decimal("10.0000")
    assert Decimal(item_row["opening_value"]) == Decimal("5000.0000")
    assert Decimal(item_row["inward_qty"]) == Decimal("20.0000")
    assert Decimal(item_row["inward_value"]) == Decimal("11000.0000")
    assert Decimal(item_row["outward_qty"]) == Decimal("15.0000")
    assert Decimal(item_row["outward_value"]) == Decimal("7750.0000")
    assert Decimal(item_row["closing_qty"]) == Decimal("15.0000")
    assert Decimal(item_row["closing_value"]) == Decimal("8250.0000")
    assert item_row["is_low_stock"] is True
    assert Decimal(stock_data["total_closing_value"]) == Decimal("8250.0000")

    historical = client.get(
        "/api/v1/reports/stock-summary?as_of_date=2026-04-02",
        headers=workspace["headers"],
    )
    assert historical.status_code == 200, historical.text
    historical_item = next(
        row
        for row in historical.json()["rows"]
        if row["item_id"] == workspace["item"]["id"]
    )
    assert Decimal(historical_item["closing_qty"]) == Decimal("30.0000")
    assert Decimal(historical_item["closing_value"]) == Decimal("16000.0000")
    assert Decimal(historical_item["outward_qty"]) == Decimal("0.0000")

    clamped = client.get(
        "/api/v1/reports/stock-summary?as_of_date=2025-03-01",
        headers=workspace["headers"],
    )
    assert clamped.status_code == 200, clamped.text
    assert clamped.json()["as_of_date"] == "2026-04-01"
    assert purchase["voucher_type"] == "PURCHASE"
    assert sale["voucher_type"] == "SALES"


def test_ledger_statement_running_balances_and_invoice_pdf_email(client):
    workspace = create_workspace(client, "reports-statement@example.com")
    _purchase, sale, _payment, _receipt = build_business_scenario(client, workspace)
    statement = client.get(
        f"/api/v1/reports/ledgers/{workspace['ledgers']['customer']}/statement",
        headers=workspace["headers"],
    )
    assert statement.status_code == 200, statement.text
    statement_data = statement.json()
    assert Decimal(statement_data["opening_balance"]) == Decimal("0.0000")
    assert statement_data["opening_type"] == "DR"
    assert [row["voucher_type"] for row in statement_data["entries"]] == [
        "SALES",
        "RECEIPT",
    ]
    assert Decimal(statement_data["entries"][0]["running_balance"]) == Decimal(
        "14160.0000"
    )
    assert Decimal(statement_data["entries"][1]["running_balance"]) == Decimal(
        "4160.0000"
    )
    assert Decimal(statement_data["closing_balance"]) == Decimal("4160.0000")
    assert statement_data["closing_type"] == "DR"

    pdf_response = client.get(
        f"/api/v1/exports/invoices/{sale['id']}/pdf",
        headers=workspace["headers"],
    )
    assert pdf_response.status_code == 200, pdf_response.text
    assert pdf_response.headers["content-type"] == "application/pdf"
    assert pdf_response.content.startswith(b"%PDF-")

    wrong_type = client.get(
        f"/api/v1/exports/invoices/{_payment['id']}/pdf",
        headers=workspace["headers"],
    )
    assert wrong_type.status_code == 422

    default_email = client.post(
        f"/api/v1/exports/invoices/{sale['id']}/email",
        headers=workspace["headers"],
        json={"recipient_email": "customer@example.com"},
    )
    assert default_email.status_code == 202, default_email.text
    assert default_email.json()["status"] == "queued_disabled"

    mock_email = MockEmailService()
    app.dependency_overrides[get_email_service] = lambda: mock_email
    try:
        mocked = client.post(
            f"/api/v1/exports/invoices/{sale['id']}/email",
            headers=workspace["headers"],
            json={"recipient_email": "customer@example.com"},
        )
    finally:
        app.dependency_overrides.pop(get_email_service, None)
    assert mocked.status_code == 202, mocked.text
    assert mocked.json()["status"] == "queued_mock"
    assert len(mock_email.sent_invoices) == 1
    assert mock_email.sent_invoices[0]["pdf_bytes"].startswith(b"%PDF-")

    credit_note = client.post(
        "/api/v1/vouchers/credit-notes",
        headers=workspace["headers"],
        json={
            "original_voucher_id": sale["id"],
            "voucher_date": "2026-04-06",
            "items": [{"item_id": workspace["item"]["id"], "quantity": "1"}],
        },
    )
    assert credit_note.status_code == 201, credit_note.text
    credit_note_pdf = client.get(
        f"/api/v1/exports/invoices/{credit_note.json()['id']}/pdf",
        headers=workspace["headers"],
    )
    assert credit_note_pdf.status_code == 200
    assert credit_note_pdf.content.startswith(b"%PDF-")


def test_excel_exports_are_valid_and_accounting_reversals_offset(client):
    workspace = create_workspace(client, "reports-excel@example.com")
    _purchase, sale, _payment, _receipt = build_business_scenario(client, workspace)

    with SessionLocal() as db:
        user = db.scalar(
            select(User).where(User.email == workspace["email"])
        )
        user.role = UserRole.ADMIN
        db.commit()

    journal = client.post(
        "/api/v1/vouchers/accounting",
        headers=workspace["headers"],
        json={
            "voucher_type": "JOURNAL",
            "voucher_date": "2026-04-06",
            "entries": [
                {"ledger_id": workspace["ledgers"]["rent"], "debit_amount": "1000"},
                {"ledger_id": workspace["ledgers"]["capital"], "credit_amount": "1000"},
            ],
        },
    )
    assert journal.status_code == 201, journal.text
    reversal = client.post(
        f"/api/v1/vouchers/{journal.json()['id']}/reverse",
        headers=workspace["headers"],
        json={"reversal_date": "2026-04-07", "reason": "Reporting reversal check"},
    )
    assert reversal.status_code == 200, reversal.text
    after_reversal = client.get(
        "/api/v1/reports/profit-loss",
        headers=workspace["headers"],
    )
    assert Decimal(after_reversal.json()["net_profit"]) == Decimal("2250.0000")

    expected_sheets = {
        ReportType.TRIAL_BALANCE: "Trial Balance",
        ReportType.PROFIT_LOSS: "Profit and Loss",
        ReportType.BALANCE_SHEET: "Balance Sheet",
        ReportType.STOCK_SUMMARY: "Stock Summary",
    }
    for report_type, sheet_name in expected_sheets.items():
        response = client.get(
            f"/api/v1/exports/reports/{report_type.value}/excel",
            headers=workspace["headers"],
        )
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        assert workbook.sheetnames == [sheet_name]
        assert workbook.active.max_row >= 2
        workbook.close()


def test_backdated_sale_cannot_consume_a_future_purchase_layer(client):
    workspace = create_workspace(
        client,
        "reports-future-layer@example.com",
        opening_quantity="0",
        opening_rate="0",
    )
    purchase = post_item(
        client,
        workspace,
        "purchases",
        {
            "voucher_date": "2026-04-04",
            "party_ledger_id": workspace["ledgers"]["supplier"],
            "account_ledger_id": workspace["ledgers"]["purchase"],
            "items": [
                {
                    "item_id": workspace["item"]["id"],
                    "quantity": "2",
                    "rate": "500",
                    "tax_percent": "0",
                }
            ],
        },
    )
    assert purchase.status_code == 201, purchase.text

    backdated_sale = post_item(
        client,
        workspace,
        "sales",
        {
            "voucher_date": "2026-04-03",
            "party_ledger_id": workspace["ledgers"]["customer"],
            "account_ledger_id": workspace["ledgers"]["sales"],
            "items": [
                {
                    "item_id": workspace["item"]["id"],
                    "quantity": "1",
                    "rate": "800",
                    "tax_percent": "0",
                }
            ],
        },
    )
    assert backdated_sale.status_code == 422

    historical = client.get(
        "/api/v1/reports/stock-summary?as_of_date=2026-04-03",
        headers=workspace["headers"],
    )
    assert historical.status_code == 200, historical.text
    item = next(
        row
        for row in historical.json()["rows"]
        if row["item_id"] == workspace["item"]["id"]
    )
    assert Decimal(item["closing_qty"]) == Decimal("0.0000")
    assert Decimal(item["closing_value"]) == Decimal("0.0000")


def test_balance_sheet_surfaces_unbalanced_opening_balances(client):
    workspace = create_workspace(client, "reports-opening-difference@example.com")
    with SessionLocal() as db:
        capital = db.get(Ledger, workspace["ledgers"]["capital"])
        capital.opening_balance = Decimal("104000")
        db.commit()
    balance_sheet = client.get(
        "/api/v1/reports/balance-sheet",
        headers=workspace["headers"],
    )
    assert balance_sheet.status_code == 200, balance_sheet.text
    data = balance_sheet.json()
    assert Decimal(data["opening_balance_difference"]) == Decimal("1000.0000")
    assert Decimal(data["total_assets"]) == Decimal("105000.0000")
    assert Decimal(data["total_liabilities_and_equity"]) == Decimal("105000.0000")
    assert data["is_balanced"] is True
