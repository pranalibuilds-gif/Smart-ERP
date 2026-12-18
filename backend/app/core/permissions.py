from app.models.membership import CompanyRole


ROLE_PERMISSIONS: dict[CompanyRole, frozenset[str]] = {
    CompanyRole.OWNER: frozenset(
        {
            "company:read",
            "company:manage",
            "members:read",
            "members:manage",
            "audit:read",
            "masters:read",
            "masters:write",
            "inventory:read",
            "inventory:write",
            "voucher:read",
            "voucher:sales",
            "voucher:accounting",
            "voucher:reverse",
            "voucher:email",
            "reports:read",
            "banking:read",
            "banking:write",
            "sales_docs:read",
            "sales_docs:write",
        }
    ),
    CompanyRole.ACCOUNTANT: frozenset(
        {
            "company:read",
            "members:read",
            "audit:read",
            "masters:read",
            "masters:write",
            "inventory:read",
            "inventory:write",
            "voucher:read",
            "voucher:sales",
            "voucher:accounting",
            "voucher:reverse",
            "voucher:email",
            "reports:read",
            "banking:read",
            "banking:write",
            "sales_docs:read",
            "sales_docs:write",
        }
    ),
    CompanyRole.BILLING_OPERATOR: frozenset(
        {
            "company:read",
            "masters:read",
            "inventory:read",
            "voucher:read",
            "voucher:sales",
            "voucher:email",
            "reports:read",
            "banking:read",
            "sales_docs:read",
            "sales_docs:write",
        }
    ),
    CompanyRole.VIEWER: frozenset(
        {
            "company:read",
            "masters:read",
            "inventory:read",
            "voucher:read",
            "reports:read",
            "banking:read",
            "sales_docs:read",
        }
    ),
}
