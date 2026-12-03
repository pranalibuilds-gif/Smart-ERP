from sqlalchemy import select

from app.models.accounting import AccountGroup, Ledger


def register(client, email="admin@example.com", full_name="Admin User"):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "secure-pass",
            "full_name": full_name,
        },
    )
    assert response.status_code == 200
    return response.json()


def company_payload(name="Apex Traders"):
    return {
        "name": name,
        "address": "Test Address",
        "tax_id": "TAX001",
        "state": "Maharashtra",
        "phone": "1234567890",
        "email": "company@example.com",
        "fy_start": "2026-04-01",
        "fy_end": "2027-03-31",
    }


def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_register_login_and_me(client):
    registered = register(client)
    token = registered["access_token"]

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "secure-pass"},
    )
    assert login.status_code == 200

    me = client.get("/api/v1/auth/me", headers=auth_headers(token))
    assert me.status_code == 200
    assert me.json()["email"] == "admin@example.com"
    assert me.json()["role"] == "admin"


def test_invalid_token_and_default_coa(client, db):
    unauthorized = client.get("/api/v1/companies")
    assert unauthorized.status_code == 401

    invalid = client.get(
        "/api/v1/companies",
        headers=auth_headers("not-a-real-token"),
    )
    assert invalid.status_code == 401

    registered = register(client, "coa@example.com")
    created = client.post(
        "/api/v1/companies",
        headers=auth_headers(registered["access_token"]),
        json=company_payload(),
    )
    assert created.status_code == 201
    company_id = created.json()["id"]

    groups = db.scalars(
        select(AccountGroup.name).where(AccountGroup.company_id == company_id)
    ).all()
    assert set(groups) >= {
        "Assets",
        "Liabilities",
        "Income",
        "Expenses",
        "Sundry Debtors",
        "Sundry Creditors",
        "Bank Accounts",
        "Cash-in-Hand",
        "Sales Accounts",
        "Purchase Accounts",
        "Direct Expenses",
        "Indirect Expenses",
        "Duties & Taxes",
    }
    cash = db.scalar(
        select(Ledger).where(
            Ledger.company_id == company_id,
            Ledger.name == "Cash",
        )
    )
    assert cash is not None


def test_operator_forbidden_from_admin_actions(client):
    operator = register(client, "operator@example.com")
    token = operator["access_token"]
    created = client.post(
        "/api/v1/companies",
        headers=auth_headers(token),
        json=company_payload("Operator Company"),
    )
    assert created.status_code == 201

    patch = client.patch(
        f"/api/v1/companies/{created.json()['id']}",
        headers=auth_headers(token),
        json={"name": "Changed"},
    )
    assert patch.status_code == 403

    delete = client.delete(
        f"/api/v1/companies/{created.json()['id']}",
        headers=auth_headers(token),
    )
    assert delete.status_code == 403


def test_fifth_company_limit(client):
    registered = register(client, "limit@example.com")
    token = registered["access_token"]
    headers = auth_headers(token)

    for index in range(5):
        response = client.post(
            "/api/v1/companies",
            headers=headers,
            json=company_payload(f"Company {index + 1}"),
        )
        assert response.status_code == 201

    sixth = client.post(
        "/api/v1/companies",
        headers=headers,
        json=company_payload("Company 6"),
    )
    assert sixth.status_code == 422
    assert "Maximum of 5" in sixth.json()["detail"]


def test_cross_user_company_isolation(client):
    first = register(client, "first@example.com")
    second = register(client, "second@example.com")

    created = client.post(
        "/api/v1/companies",
        headers=auth_headers(first["access_token"]),
        json=company_payload("Private Company"),
    )
    assert created.status_code == 201
    company_id = created.json()["id"]

    direct = client.get(
        f"/api/v1/companies/{company_id}",
        headers=auth_headers(second["access_token"]),
    )
    assert direct.status_code == 404

    tenant_header = client.get(
        f"/api/v1/companies/{company_id}",
        headers={
            **auth_headers(second["access_token"]),
            "X-Company-ID": company_id,
        },
    )
    assert tenant_header.status_code == 403
