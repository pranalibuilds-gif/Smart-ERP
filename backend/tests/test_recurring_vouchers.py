from datetime import date
from decimal import Decimal

from app.models.recurring import RecurringFrequency
from app.services.recurring_service import _advance_date


def register(client, email):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "secure-pass",
            "full_name": "Recurring Tester",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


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


def company_headers(token, company_id):
    return {
        "Authorization": f"Bearer {token}",
        "X-Company-ID": str(company_id),
    }


def create_ledgers(client, headers):
    groups = {
        group["name"]: group["id"]
        for group in client.get("/api/v1/masters/groups", headers=headers).json()
    }
    cash = next(
        ledger
        for ledger in client.get("/api/v1/masters/ledgers", headers=headers).json()
        if ledger["name"] == "Cash"
    )
    expense = client.post(
        "/api/v1/masters/ledgers",
        headers=headers,
        json={
            "name": "Recurring Rent Expense",
            "group_id": groups["Direct Expenses"],
        },
    )
    assert expense.status_code == 201, expense.text
    return {"cash": cash["id"], "expense": expense.json()["id"]}


def template_payload(ledgers, *, start_date, name="Monthly Rent", end_date=None):
    return {
        "name": name,
        "frequency": "MONTHLY",
        "start_date": start_date,
        "end_date": end_date,
        "payload": {
            "voucher_type": "PAYMENT",
            "narration": "Monthly rent",
            "entries": [
                {"ledger_id": ledgers["expense"], "debit_amount": "1250"},
                {"ledger_id": ledgers["cash"], "credit_amount": "1250"},
            ],
        },
    }


def test_recurring_template_runs_atomically_and_clamps_month_end(client):
    token = register(client, "recurring-month-end@example.com")
    company = create_company(client, token, "Recurring Month-End Company")
    headers = company_headers(token, company["id"])
    ledgers = create_ledgers(client, headers)

    template = client.post(
        "/api/v1/recurring-templates",
        headers=headers,
        json=template_payload(
            ledgers,
            start_date="2026-04-30",
            end_date="2026-05-30",
        ),
    )
    assert template.status_code == 201, template.text
    template_id = template.json()["id"]
    assert template.json()["next_run_date"] == "2026-04-30"

    run = client.post(
        f"/api/v1/recurring-templates/{template_id}/run",
        headers=headers,
        params={"run_date": "2026-04-30"},
    )
    assert run.status_code == 200, run.text
    posted_template = run.json()["template"]
    voucher_id = run.json()["voucher_id"]
    assert posted_template["last_run_date"] == "2026-04-30"
    assert posted_template["next_run_date"] == "2026-05-30"
    assert posted_template["last_voucher_id"] == voucher_id

    voucher = client.get(
        f"/api/v1/vouchers/{voucher_id}", headers=headers
    )
    assert voucher.status_code == 200
    assert voucher.json()["voucher_type"] == "PAYMENT"
    assert voucher.json()["voucher_date"] == "2026-04-30"
    debit = sum(Decimal(line["debit_amount"]) for line in voucher.json()["entries"])
    credit = sum(Decimal(line["credit_amount"]) for line in voucher.json()["entries"])
    assert debit == credit == Decimal("1250.0000")

    not_due = client.post(
        f"/api/v1/recurring-templates/{template_id}/run",
        headers=headers,
        params={"run_date": "2026-04-30"},
    )
    assert not_due.status_code == 422

    final_run = client.post(
        f"/api/v1/recurring-templates/{template_id}/run",
        headers=headers,
        params={"run_date": "2026-05-30"},
    )
    assert final_run.status_code == 200, final_run.text
    assert final_run.json()["template"]["status"] == "COMPLETED"
    assert final_run.json()["template"]["next_run_date"] == "2026-06-30"

    completed_again = client.post(
        f"/api/v1/recurring-templates/{template_id}/run",
        headers=headers,
        params={"run_date": "2026-06-30"},
    )
    assert completed_again.status_code == 422

    january_template = client.post(
        "/api/v1/recurring-templates",
        headers=headers,
        json=template_payload(
            ledgers,
            start_date="2027-01-31",
            end_date="2027-02-28",
            name="January Month-End",
        ),
    )
    assert january_template.status_code == 201, january_template.text
    january_run = client.post(
        f"/api/v1/recurring-templates/{january_template.json()['id']}/run",
        headers=headers,
        params={"run_date": "2027-01-31"},
    )
    assert january_run.status_code == 200, january_run.text
    assert january_run.json()["template"]["next_run_date"] == "2027-02-28"


def test_run_due_skips_future_and_paused_and_month_end_clamps(client):
    assert _advance_date(
        date(2026, 1, 31),
        RecurringFrequency.MONTHLY,
    ).isoformat() == "2026-02-28"

    token = register(client, "recurring-batch@example.com")
    company = create_company(client, token, "Recurring Batch Company")
    headers = company_headers(token, company["id"])
    ledgers = create_ledgers(client, headers)

    due = client.post(
        "/api/v1/recurring-templates",
        headers=headers,
        json=template_payload(ledgers, start_date="2026-04-30", name="Due Rent"),
    )
    future = client.post(
        "/api/v1/recurring-templates",
        headers=headers,
        json=template_payload(ledgers, start_date="2026-05-01", name="Future Rent"),
    )
    paused = client.post(
        "/api/v1/recurring-templates",
        headers=headers,
        json=template_payload(ledgers, start_date="2026-04-30", name="Paused Rent"),
    )
    assert all(response.status_code == 201 for response in (due, future, paused))

    pause_response = client.patch(
        f"/api/v1/recurring-templates/{paused.json()['id']}",
        headers=headers,
        json={"status": "PAUSED"},
    )
    assert pause_response.status_code == 200, pause_response.text
    paused_run = client.post(
        f"/api/v1/recurring-templates/{paused.json()['id']}/run",
        headers=headers,
        params={"run_date": "2026-04-30"},
    )
    assert paused_run.status_code == 422

    batch = client.post(
        "/api/v1/recurring-templates/run-due",
        headers=headers,
        params={"as_of_date": "2026-04-30"},
    )
    assert batch.status_code == 200, batch.text
    assert len(batch.json()["results"]) == 1
    assert batch.json()["results"][0]["template"]["id"] == due.json()["id"]

    due_templates = client.get(
        "/api/v1/recurring-templates",
        headers=headers,
        params={"due_only": "true", "as_of_date": "2026-04-30"},
    )
    assert due_templates.status_code == 200
    assert due_templates.json() == []


def test_recurring_payload_validation_rbac_and_company_isolation(client):
    owner_token = register(client, "recurring-owner@example.com")
    company = create_company(client, owner_token, "Recurring Owner Company")
    owner_headers = company_headers(owner_token, company["id"])
    owner_ledgers = create_ledgers(client, owner_headers)

    invalid_payload = template_payload(
        owner_ledgers, start_date="2026-04-01", name="Unbalanced Rent"
    )
    invalid_payload["payload"]["entries"][1]["credit_amount"] = "1200"
    unbalanced = client.post(
        "/api/v1/recurring-templates",
        headers=owner_headers,
        json=invalid_payload,
    )
    assert unbalanced.status_code == 422

    foreign_token = register(client, "recurring-foreign@example.com")
    foreign_company = create_company(
        client, foreign_token, "Recurring Foreign Company"
    )
    foreign_headers = company_headers(foreign_token, foreign_company["id"])
    foreign_ledgers = create_ledgers(client, foreign_headers)
    cross_company_payload = template_payload(
        owner_ledgers, start_date="2026-04-01", name="Cross Company Ledger"
    )
    cross_company_payload["payload"]["entries"][0]["ledger_id"] = (
        foreign_ledgers["expense"]
    )
    rejected = client.post(
        "/api/v1/recurring-templates",
        headers=owner_headers,
        json=cross_company_payload,
    )
    assert rejected.status_code == 404

    own_template = client.post(
        "/api/v1/recurring-templates",
        headers=owner_headers,
        json=template_payload(
            owner_ledgers, start_date="2026-04-01", name="Owner Rent"
        ),
    )
    assert own_template.status_code == 201, own_template.text
    invalid_update_payload = template_payload(
        owner_ledgers, start_date="2026-04-01", name="Ignored Name"
    )["payload"]
    invalid_update_payload["entries"][1]["credit_amount"] = "1"
    invalid_update = client.patch(
        f"/api/v1/recurring-templates/{own_template.json()['id']}",
        headers=owner_headers,
        json={"payload": invalid_update_payload},
    )
    assert invalid_update.status_code == 422

    hidden = client.get(
        f"/api/v1/recurring-templates/{own_template.json()['id']}",
        headers=foreign_headers,
    )
    assert hidden.status_code == 404

    invite = client.post(
        "/api/v1/members/invite",
        headers=owner_headers,
        json={"email": "recurring-viewer@example.com", "role": "VIEWER"},
    )
    assert invite.status_code == 201, invite.text
    viewer_token = register(client, "recurring-viewer@example.com")
    accepted = client.post(
        f"/api/v1/members/invitations/{invite.json()['id']}/accept",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert accepted.status_code == 200, accepted.text
    viewer_headers = company_headers(viewer_token, company["id"])

    readable = client.get("/api/v1/recurring-templates", headers=viewer_headers)
    assert readable.status_code == 200
    forbidden_create = client.post(
        "/api/v1/recurring-templates",
        headers=viewer_headers,
        json=template_payload(
            owner_ledgers, start_date="2026-04-01", name="Viewer Rent"
        ),
    )
    assert forbidden_create.status_code == 403
    forbidden_run = client.post(
        f"/api/v1/recurring-templates/{own_template.json()['id']}/run",
        headers=viewer_headers,
        params={"run_date": "2026-04-01"},
    )
    assert forbidden_run.status_code == 403
