from decimal import Decimal

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.voucher import VoucherEntry


def create_banking_workspace(client, email):
    register = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secure-pass", "full_name": "BRS Tester"},
    )
    assert register.status_code == 200
    token = register.json()["access_token"]
    company_response = client.post(
        "/api/v1/companies",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "BRS Company",
            "fy_start": "2026-04-01",
            "fy_end": "2027-03-31",
        },
    )
    assert company_response.status_code == 201
    company = company_response.json()
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Company-ID": company["id"],
    }
    groups = {
        group["name"]: group["id"]
        for group in client.get("/api/v1/masters/groups", headers=headers).json()
    }
    def create_ledger(name, group):
        response = client.post(
            "/api/v1/masters/ledgers",
            headers=headers,
            json={"name": name, "group_id": groups[group]},
        )
        assert response.status_code == 201, response.text
        return response.json()

    bank = create_ledger("BRS Bank", "Bank Accounts")
    sales = create_ledger("BRS Sales", "Sales Accounts")
    customer = create_ledger("BRS Customer", "Sundry Debtors")
    party = create_ledger("BRS Party", "Sundry Debtors")
    return {
        "headers": headers,
        "company": company,
        "bank": bank,
        "sales": sales,
        "customer": customer,
        "party": party,
    }


def test_brs_import_duplicate_and_non_bank_validation(client):
    workspace = create_banking_workspace(client, "brs-import@example.com")
    headers = workspace["headers"]
    csv_text = (
        "date,description,reference_no,withdrawal,deposit,balance\n"
        "2026-05-01,Deposit,REF1,,1000,1000\n"
        "2026-05-02,Payment,REF2,200,,800\n"
    )
    response = client.post(
        "/api/v1/banking/statements/import",
        headers=headers,
        params={"bank_ledger_id": workspace["bank"]["id"]},
        files={"file": ("statement.csv", csv_text, "text/csv")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["imported_count"] == 2
    reimport = client.post(
        "/api/v1/banking/statements/import",
        headers=headers,
        params={"bank_ledger_id": workspace["bank"]["id"]},
        files={"file": ("statement.csv", csv_text, "text/csv")},
    )
    assert reimport.status_code == 200
    assert reimport.json()["skipped_duplicate_count"] == 2

    rejected = client.post(
        "/api/v1/banking/statements/import",
        headers=headers,
        params={"bank_ledger_id": workspace["sales"]["id"]},
        files={"file": ("statement.csv", csv_text, "text/csv")},
    )
    assert rejected.status_code == 422, rejected.text


def test_brs_match_and_summary(client):
    workspace = create_banking_workspace(client, "brs-match@example.com")
    headers = workspace["headers"]
    receipt = client.post(
        "/api/v1/vouchers/accounting",
        headers=headers,
        json={
            "voucher_type": "RECEIPT",
            "voucher_date": "2026-05-01",
            "entries": [
                {"ledger_id": workspace["bank"]["id"], "debit_amount": "100", "credit_amount": "0"},
                {"ledger_id": workspace["party"]["id"], "debit_amount": "0", "credit_amount": "100"},
            ],
        },
    )
    assert receipt.status_code == 201, receipt.text
    bank_entry = next(
        entry for entry in receipt.json()["entries"]
        if entry["ledger_id"] == workspace["bank"]["id"]
    )

    csv_text = (
        "date,description,reference_no,withdrawal,deposit,balance\n"
        "2026-05-01,Receipt,REF1,,100,100\n"
    )
    imported = client.post(
        "/api/v1/banking/statements/import",
        headers=headers,
        params={"bank_ledger_id": workspace["bank"]["id"]},
        files={"file": ("statement.csv", csv_text, "text/csv")},
    )
    assert imported.status_code == 200
    lines = client.get(
        "/api/v1/banking/statements",
        headers=headers,
        params={"bank_ledger_id": workspace["bank"]["id"]},
    )
    line = lines.json()[0]
    matched = client.post(
        f"/api/v1/banking/statements/{line['id']}/match",
        headers=headers,
        json={"voucher_entry_id": bank_entry["id"]},
    )
    assert matched.status_code == 200, matched.text
    assert matched.json()["status"] == "MATCHED"

    mismatch = client.post(
        "/api/v1/banking/statements/import",
        headers=headers,
        params={"bank_ledger_id": workspace["bank"]["id"]},
        files={
            "file": (
                "statement2.csv",
                "date,description,reference_no,withdrawal,deposit,balance\n"
                "2026-05-02,Payment,REF2,50,,50\n",
                "text/csv",
            )
        },
    )
    assert mismatch.status_code == 200
    uncleared_receipt = client.post(
        "/api/v1/vouchers/accounting",
        headers=headers,
        json={
            "voucher_type": "RECEIPT",
            "voucher_date": "2026-05-02",
            "entries": [
                {"ledger_id": workspace["bank"]["id"], "debit_amount": "75", "credit_amount": "0"},
                {"ledger_id": workspace["party"]["id"], "debit_amount": "0", "credit_amount": "75"},
            ],
        },
    )
    assert uncleared_receipt.status_code == 201
    mismatch_entry = next(
        entry for entry in uncleared_receipt.json()["entries"]
        if entry["ledger_id"] == workspace["bank"]["id"]
    )
    mismatch_lines = client.get(
        "/api/v1/banking/statements",
        headers=headers,
        params={"bank_ledger_id": workspace["bank"]["id"], "status": "UNMATCHED"},
    )
    mismatch_line = next(
        row for row in mismatch_lines.json()
        if row["reference_no"] == "REF2"
    )
    mismatched_match = client.post(
        f"/api/v1/banking/statements/{mismatch_line['id']}/match",
        headers=headers,
        json={"voucher_entry_id": mismatch_entry["id"]},
    )
    assert mismatched_match.status_code == 422

    double_csv = (
        "date,description,reference_no,withdrawal,deposit,balance\n"
        "2026-05-05,Duplicate Entry,REF3,,100,200\n"
    )
    double_import = client.post(
        "/api/v1/banking/statements/import",
        headers=headers,
        params={"bank_ledger_id": workspace["bank"]["id"]},
        files={"file": ("double.csv", double_csv, "text/csv")},
    )
    assert double_import.status_code == 200
    double_line = next(
        row for row in client.get(
            "/api/v1/banking/statements",
            headers=headers,
            params={"bank_ledger_id": workspace["bank"]["id"]},
        ).json()
        if row["reference_no"] == "REF3"
    )
    double_match = client.post(
        f"/api/v1/banking/statements/{double_line['id']}/match",
        headers=headers,
        json={"voucher_entry_id": bank_entry["id"]},
    )
    assert double_match.status_code == 409

    payment = client.post(
        "/api/v1/vouchers/accounting",
        headers=headers,
        json={
            "voucher_type": "PAYMENT",
            "voucher_date": "2026-05-04",
            "entries": [
                {"ledger_id": workspace["party"]["id"], "debit_amount": "50", "credit_amount": "0"},
                {"ledger_id": workspace["bank"]["id"], "debit_amount": "0", "credit_amount": "50"},
            ],
        },
    )
    assert payment.status_code == 201, payment.text
    summary = client.get(
        "/api/v1/banking/reconciliation-summary",
        headers=headers,
        params={"bank_ledger_id": workspace["bank"]["id"], "as_of_date": "2026-05-31"},
    )
    assert summary.status_code == 200, summary.text
    brs = summary.json()
    assert Decimal(brs["balance_as_per_books"]) == Decimal("125.0000")
    assert Decimal(brs["unpresented_payments"]) == Decimal("50.0000")
    assert Decimal(brs["uncleared_deposits"]) == Decimal("75.0000")
    assert Decimal(brs["reconciled_bank_balance"]) == Decimal("100.0000")


def test_cheque_lifecycle_pdc_and_duplicate(client):
    workspace = create_banking_workspace(client, "cheques@example.com")
    headers = workspace["headers"]
    received = client.post(
        "/api/v1/banking/cheques",
        headers=headers,
        json={
            "bank_ledger_id": workspace["bank"]["id"],
            "party_ledger_id": workspace["party"]["id"],
            "cheque_number": "CHQ-001",
            "cheque_date": "2027-01-15",
            "amount": "500",
            "cheque_type": "RECEIVED",
        },
    )
    assert received.status_code == 201, received.text
    cheque_id = received.json()["id"]

    deposited = client.post(
        f"/api/v1/banking/cheques/{cheque_id}/status",
        headers=headers,
        json={"status": "DEPOSITED", "event_date": "2026-12-20"},
    )
    assert deposited.status_code == 200, deposited.text
    cleared = client.post(
        f"/api/v1/banking/cheques/{cheque_id}/status",
        headers=headers,
        json={"status": "CLEARED", "event_date": "2026-12-21"},
    )
    assert cleared.status_code == 200, cleared.text
    invalid = client.post(
        f"/api/v1/banking/cheques/{cheque_id}/status",
        headers=headers,
        json={"status": "PENDING"},
    )
    assert invalid.status_code == 422

    bounced = client.post(
        "/api/v1/banking/cheques",
        headers=headers,
        json={
            "bank_ledger_id": workspace["bank"]["id"],
            "party_ledger_id": workspace["party"]["id"],
            "cheque_number": "CHQ-002",
            "cheque_date": "2026-12-22",
            "amount": "250",
            "cheque_type": "ISSUED",
        },
    )
    assert bounced.status_code == 201, bounced.text
    bounced_id = bounced.json()["id"]
    client.post(
        f"/api/v1/banking/cheques/{bounced_id}/status",
        headers=headers,
        json={"status": "DEPOSITED", "event_date": "2026-12-22"},
    )
    bounce = client.post(
        f"/api/v1/banking/cheques/{bounced_id}/status",
        headers=headers,
        json={"status": "BOUNCED", "event_date": "2026-12-23", "bounce_reason": "Insufficient funds"},
    )
    assert bounce.status_code == 200, bounce.text

    duplicate = client.post(
        "/api/v1/banking/cheques",
        headers=headers,
        json={
            "bank_ledger_id": workspace["bank"]["id"],
            "cheque_number": "CHQ-001",
            "cheque_date": "2027-02-01",
            "amount": "100",
            "cheque_type": "RECEIVED",
        },
    )
    assert duplicate.status_code == 409

    pdcs = client.get(
        "/api/v1/banking/cheques",
        headers=headers,
        params={"is_pdc": "true"},
    )
    assert pdcs.status_code == 200
    assert any(row["cheque_number"] == "CHQ-001" for row in pdcs.json())
