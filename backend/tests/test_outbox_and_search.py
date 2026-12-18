from uuid import UUID

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.outbox import EmailOutbox, OutboxStatus
from app.models.user import User
from app.services.outbox_service import enqueue_email, process_pending_emails


def register(client, email):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "secure-pass",
            "full_name": "Outbox Search Tester",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def create_workspace(client, email, company_name):
    token = register(client, email)
    company_response = client.post(
        "/api/v1/companies",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": company_name,
            "state_code": "27",
            "fy_start": "2026-04-01",
            "fy_end": "2027-03-31",
        },
    )
    assert company_response.status_code == 201, company_response.text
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
            json={
                "name": name,
                "group_id": groups[group],
                "state_code": "27" if group == "Sundry Debtors" else None,
            },
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    ledgers = {
        "customer": create_ledger("Needle Customer", "Sundry Debtors"),
        "sales": create_ledger("Needle Revenue", "Sales Accounts"),
    }
    unit = client.post(
        "/api/v1/masters/units",
        headers=headers,
        json={"name": "Needle Unit", "symbol": "NDU"},
    )
    stock_group = client.post(
        "/api/v1/masters/stock-groups",
        headers=headers,
        json={"name": "Needle Products"},
    )
    assert unit.status_code == stock_group.status_code == 201
    item = client.post(
        "/api/v1/masters/items",
        headers=headers,
        json={
            "name": "Needle Widget",
            "sku": "NEEDLE-SKU",
            "hsn_code": "NEEDLE-HSN",
            "unit_id": unit.json()["id"],
            "stock_group_id": stock_group.json()["id"],
            "opening_quantity": "5",
            "opening_rate": "10",
        },
    )
    assert item.status_code == 201, item.text
    return {
        "token": token,
        "company": company,
        "headers": headers,
        "ledgers": ledgers,
        "item": item.json(),
    }


def create_searchable_documents(client, workspace):
    headers = workspace["headers"]
    sale = client.post(
        "/api/v1/vouchers/sales",
        headers=headers,
        json={
            "voucher_date": "2026-04-02",
            "party_ledger_id": workspace["ledgers"]["customer"],
            "account_ledger_id": workspace["ledgers"]["sales"],
            "narration": "Needle sales search",
            "items": [
                {
                    "item_id": workspace["item"]["id"],
                    "quantity": "1",
                    "rate": "20",
                }
            ],
        },
    )
    assert sale.status_code == 201, sale.text
    document = client.post(
        "/api/v1/sales-documents",
        headers=headers,
        json={
            "document_type": "QUOTATION",
            "document_date": "2026-04-03",
            "party_ledger_id": workspace["ledgers"]["customer"],
            "sales_ledger_id": workspace["ledgers"]["sales"],
            "notes": "Needle quotation search",
            "items": [
                {
                    "item_id": workspace["item"]["id"],
                    "quantity": "1",
                    "rate": "25",
                }
            ],
        },
    )
    assert document.status_code == 201, document.text
    return sale.json(), document.json()


class MockSender:
    def __init__(self, *, failure=None):
        self.failure = failure
        self.sent = []

    def send_email(
        self,
        *,
        to_email,
        subject,
        body_text,
        body_html,
        attachment=None,
    ):
        if self.failure:
            raise RuntimeError(self.failure)
        self.sent.append(
            {
                "to_email": to_email,
                "subject": subject,
                "body_text": body_text,
                "body_html": body_html,
                "attachment": attachment,
            }
        )


def test_invoice_email_outbox_success_and_retry_failure(client, db):
    workspace = create_workspace(
        client, "outbox-success@example.com", "Outbox Success Company"
    )
    sale, _document = create_searchable_documents(client, workspace)
    queued = client.post(
        f"/api/v1/exports/invoices/{sale['id']}/email",
        headers=workspace["headers"],
        json={"recipient_email": "customer@example.com"},
    )
    assert queued.status_code == 202, queued.text
    assert queued.json()["status"] == "queued"
    outbox = db.scalar(
        select(EmailOutbox).where(
            EmailOutbox.attachment_entity_id == sale["id"]
        )
    )
    assert outbox is not None
    assert outbox.status == OutboxStatus.PENDING
    assert outbox.attempts == 0

    sender = MockSender()
    result = process_pending_emails(db, limit=10, sender=sender)
    assert result == {"processed": 1, "sent": 1, "failed": 0}
    db.refresh(outbox)
    assert outbox.status == OutboxStatus.SENT
    assert outbox.attempts == 1
    assert outbox.sent_at is not None
    assert sender.sent[0]["attachment"][1].startswith(b"%PDF-")

    user = db.scalar(
        select(User).where(User.email == "outbox-success@example.com")
    )
    failed_message = enqueue_email(
        db,
        company_id=UUID(workspace["company"]["id"]),
        to_email="failure@example.com",
        subject="Retry test",
        body_text="This should fail twice",
        created_by=user.id,
    )
    failed_message.max_attempts = 2
    db.commit()
    failing_sender = MockSender(failure="SMTP unavailable")
    first = process_pending_emails(db, limit=10, sender=failing_sender)
    assert first == {"processed": 1, "sent": 0, "failed": 0}
    db.refresh(failed_message)
    assert failed_message.status == OutboxStatus.PENDING
    assert failed_message.attempts == 1

    second = process_pending_emails(db, limit=10, sender=failing_sender)
    assert second == {"processed": 1, "sent": 0, "failed": 1}
    db.refresh(failed_message)
    assert failed_message.status == OutboxStatus.FAILED
    assert failed_message.attempts == 2
    assert failed_message.last_error == "SMTP unavailable"


def test_global_search_returns_company_scoped_normalized_results(client):
    workspace = create_workspace(
        client, "search-owner@example.com", "Search Owner Company"
    )
    sale, document = create_searchable_documents(client, workspace)
    foreign = create_workspace(
        client, "search-foreign@example.com", "Search Foreign Company"
    )
    create_searchable_documents(client, foreign)

    results = client.get(
        "/api/v1/search",
        headers=workspace["headers"],
        params={"q": "needle", "limit": 20},
    )
    assert results.status_code == 200, results.text
    found_types = {result["entity_type"] for result in results.json()}
    assert {"ledger", "stock_item", "voucher", "sales_document"} <= found_types
    titles = {result["title"] for result in results.json()}
    assert "Needle Customer" in titles
    assert "Needle Widget" in titles
    assert sale["voucher_number"] in titles
    assert document["document_number"] in titles
    assert all(
        foreign["company"]["id"] not in str(result)
        for result in results.json()
    )
    assert all(
        set(result) == {"entity_type", "id", "title", "subtitle", "route"}
        for result in results.json()
    )
    assert all(result["route"].startswith("/") for result in results.json())

    too_short = client.get(
        "/api/v1/search",
        headers=workspace["headers"],
        params={"q": "n"},
    )
    assert too_short.status_code == 422


def test_email_worker_skips_rows_locked_by_another_worker(client, db):
    workspace = create_workspace(
        client, "outbox-lock@example.com", "Outbox Lock Company"
    )
    user = db.scalar(
        select(User).where(User.email == "outbox-lock@example.com")
    )
    outbox = enqueue_email(
        db,
        company_id=UUID(workspace["company"]["id"]),
        to_email="locked@example.com",
        subject="Locked message",
        body_text="Another worker owns this row",
        created_by=user.id,
    )
    db.commit()
    locked_session = SessionLocal()
    try:
        locked_session.scalar(
            select(EmailOutbox)
            .where(EmailOutbox.id == outbox.id)
            .with_for_update()
        )
        result = process_pending_emails(db, limit=1, sender=MockSender())
        assert result == {"processed": 0, "sent": 0, "failed": 0}
    finally:
        locked_session.rollback()
        locked_session.close()

    processed = process_pending_emails(db, limit=1, sender=MockSender())
    assert processed == {"processed": 1, "sent": 1, "failed": 0}
