from sqlalchemy import select

from app.models.membership import (
    CompanyMembership,
    CompanyRole,
    MembershipStatus,
)


def register(client, email):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "secure-pass",
            "full_name": "RBAC Tester",
        },
    )
    assert response.status_code == 200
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


def invite(client, token, company_id, email, role):
    return client.post(
        "/api/v1/members/invite",
        headers=company_headers(token, company_id),
        json={"email": email, "role": role},
    )


def test_owner_membership_invitation_and_last_owner_guard(client, db):
    owner_token = register(client, "phase14-owner@example.com")
    company = create_company(client, owner_token, "Phase 14 Owner Company")
    owner_membership = db.scalar(
        select(CompanyMembership).where(
            CompanyMembership.company_id == company["id"],
            CompanyMembership.role == CompanyRole.OWNER,
        )
    )
    assert owner_membership is not None
    assert owner_membership.status == MembershipStatus.ACTIVE

    invite_response = invite(
        client,
        owner_token,
        company["id"],
        "phase14-accountant@example.com",
        "ACCOUNTANT",
    )
    assert invite_response.status_code == 201, invite_response.text
    invitation_id = invite_response.json()["id"]
    duplicate = invite(
        client,
        owner_token,
        company["id"],
        "phase14-accountant@example.com",
        "VIEWER",
    )
    assert duplicate.status_code == 409

    pending_members = client.get(
        "/api/v1/members",
        headers=company_headers(owner_token, company["id"]),
    )
    assert pending_members.status_code == 200
    assert any(
        member["id"] == invitation_id and member["status"] == "INVITED"
        for member in pending_members.json()
    )
    wrong_user_token = register(client, "phase14-wrong-user@example.com")
    wrong_accept = client.post(
        f"/api/v1/members/invitations/{invitation_id}/accept",
        headers={"Authorization": f"Bearer {wrong_user_token}"},
    )
    assert wrong_accept.status_code == 403

    accountant_token = register(client, "phase14-accountant@example.com")
    accepted = client.post(
        f"/api/v1/members/invitations/{invitation_id}/accept",
        headers={"Authorization": f"Bearer {accountant_token}"},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "ACTIVE"

    last_owner_demotion = client.patch(
        f"/api/v1/members/{owner_membership.id}",
        headers=company_headers(owner_token, company["id"]),
        json={"role": "ACCOUNTANT"},
    )
    assert last_owner_demotion.status_code == 422
    last_owner_revoke = client.delete(
        f"/api/v1/members/{owner_membership.id}",
        headers=company_headers(owner_token, company["id"]),
    )
    assert last_owner_revoke.status_code == 422

    promoted = client.patch(
        f"/api/v1/members/{invitation_id}",
        headers=company_headers(owner_token, company["id"]),
        json={"role": "OWNER"},
    )
    assert promoted.status_code == 200, promoted.text
    revoked_owner = client.delete(
        f"/api/v1/members/{owner_membership.id}",
        headers=company_headers(owner_token, company["id"]),
    )
    assert revoked_owner.status_code == 200
    assert revoked_owner.json()["status"] == "REVOKED"
    assert client.get(
        "/api/v1/reports/trial-balance",
        headers=company_headers(owner_token, company["id"]),
    ).status_code == 403

    accountant_headers = company_headers(accountant_token, company["id"])
    audit = client.get("/api/v1/audit-logs", headers=accountant_headers)
    assert audit.status_code == 200
    actions = {entry["action"] for entry in audit.json()}
    assert {"MEMBER_INVITED", "MEMBER_INVITATION_ACCEPTED", "MEMBER_ROLE_UPDATED"} <= actions
    filtered_audit = client.get(
        "/api/v1/audit-logs",
        headers=accountant_headers,
        params={
            "action": "MEMBER_INVITED",
            "entity_type": "CompanyMembership",
            "user_id": str(owner_membership.user_id),
        },
    )
    assert filtered_audit.status_code == 200
    assert len(filtered_audit.json()) == 1
    future_audit = client.get(
        "/api/v1/audit-logs",
        headers=accountant_headers,
        params={"date_from": "2099-01-01", "date_to": "2099-12-31"},
    )
    assert future_audit.status_code == 200
    assert future_audit.json() == []
    invalid_range = client.get(
        "/api/v1/audit-logs",
        headers=accountant_headers,
        params={"date_from": "2026-12-31", "date_to": "2026-01-01"},
    )
    assert invalid_range.status_code == 422
    visible_members = client.get("/api/v1/members", headers=accountant_headers)
    assert visible_members.status_code == 200
    assert all(member["status"] != "REVOKED" for member in visible_members.json())


def test_viewer_and_billing_operator_permissions_are_company_scoped(client):
    owner_token = register(client, "phase14-permission-owner@example.com")
    company = create_company(client, owner_token, "Phase 14 Permission Company")
    owner_headers = company_headers(owner_token, company["id"])

    groups = {
        group["name"]: group["id"]
        for group in client.get("/api/v1/masters/groups", headers=owner_headers).json()
    }
    unit = client.post(
        "/api/v1/masters/units",
        headers=owner_headers,
        json={"name": "Phase14 Piece", "symbol": "P14"},
    )
    assert unit.status_code == 201, unit.text
    stock_group = client.post(
        "/api/v1/masters/stock-groups",
        headers=owner_headers,
        json={"name": "Phase14 Goods"},
    )
    assert stock_group.status_code == 201, stock_group.text
    item = client.post(
        "/api/v1/masters/items",
        headers=owner_headers,
        json={
            "name": "Phase14 Item",
            "sku": "P14-ITEM",
            "unit_id": unit.json()["id"],
            "stock_group_id": stock_group.json()["id"],
            "opening_quantity": "10",
            "opening_rate": "100",
        },
    )
    assert item.status_code == 201, item.text
    customer = client.post(
        "/api/v1/masters/ledgers",
        headers=owner_headers,
        json={"name": "Phase14 Customer", "group_id": groups["Sundry Debtors"]},
    )
    sales_ledger = client.post(
        "/api/v1/masters/ledgers",
        headers=owner_headers,
        json={"name": "Phase14 Sales", "group_id": groups["Sales Accounts"]},
    )
    assert customer.status_code == 201
    assert sales_ledger.status_code == 201

    viewer_invite = invite(
        client,
        owner_token,
        company["id"],
        "phase14-viewer@example.com",
        "VIEWER",
    )
    viewer_token = register(client, "phase14-viewer@example.com")
    accepted_viewer = client.post(
        f"/api/v1/members/invitations/{viewer_invite.json()['id']}/accept",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert accepted_viewer.status_code == 200
    viewer_headers = company_headers(viewer_token, company["id"])

    report = client.get("/api/v1/reports/trial-balance", headers=viewer_headers)
    assert report.status_code == 200
    blocked_master = client.post(
        "/api/v1/masters/units",
        headers=viewer_headers,
        json={"name": "Viewer Unit", "symbol": "VU"},
    )
    assert blocked_master.status_code == 403
    blocked_voucher = client.post(
        "/api/v1/vouchers/sales",
        headers=viewer_headers,
        json={
            "voucher_date": "2026-04-02",
            "party_ledger_id": customer.json()["id"],
            "account_ledger_id": sales_ledger.json()["id"],
            "items": [
                {"item_id": item.json()["id"], "quantity": "1", "rate": "300"}
            ],
        },
    )
    assert blocked_voucher.status_code == 403

    billing_invite = invite(
        client,
        owner_token,
        company["id"],
        "phase14-billing@example.com",
        "BILLING_OPERATOR",
    )
    billing_token = register(client, "phase14-billing@example.com")
    accepted_billing = client.post(
        f"/api/v1/members/invitations/{billing_invite.json()['id']}/accept",
        headers={"Authorization": f"Bearer {billing_token}"},
    )
    assert accepted_billing.status_code == 200
    billing_headers = company_headers(billing_token, company["id"])
    sale = client.post(
        "/api/v1/vouchers/sales",
        headers=billing_headers,
        json={
            "voucher_date": "2026-04-02",
            "party_ledger_id": customer.json()["id"],
            "account_ledger_id": sales_ledger.json()["id"],
            "items": [
                {"item_id": item.json()["id"], "quantity": "1", "rate": "300"}
            ],
        },
    )
    assert sale.status_code == 201, sale.text
    reverse = client.post(
        f"/api/v1/vouchers/{sale.json()['id']}/reverse",
        headers=billing_headers,
        json={"reason": "Not permitted"},
    )
    assert reverse.status_code == 403
    assert client.get("/api/v1/audit-logs", headers=billing_headers).status_code == 403
    assert client.post(
        "/api/v1/masters/units",
        headers=billing_headers,
        json={"name": "Billing Unit", "symbol": "BU"},
    ).status_code == 403

    other_company = create_company(client, owner_token, "Phase 14 Other Company")
    cross_company = client.get(
        "/api/v1/reports/trial-balance",
        headers=company_headers(viewer_token, other_company["id"]),
    )
    assert cross_company.status_code == 403
