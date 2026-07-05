import asyncio
import uuid
import random
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.database.session import AsyncSessionLocal
from app.core.security import hash_password
from app.modules.auth.models import User, Role, UserCompanyRole, Permission
from app.shared.constants.permissions import ALL_PERMISSIONS, INVOICE_VIEW, REPORT_VIEW, VOUCHER_VIEW, MASTERS_VIEW
from app.modules.companies.models import Company, FinancialYear
from app.modules.masters.models import AccountGroup, Ledger, Unit, StockGroup, StockItem, Warehouse
from app.modules.parties.models import Party
from app.modules.vouchers.models import Voucher, VoucherEntry, InventoryTransaction, VoucherSequence
from app.modules.billing.models import Invoice, InvoiceItem
from app.modules.audit.models import AuditLog
from app.modules.notifications.models import Notification
from app.shared.constants.business import (
    AccountNature, BalanceType, ItemType, LedgerType,
    VoucherType, VoucherStatus, DocumentType, InvoiceStatus
)

async def seed_data():
    async with AsyncSessionLocal() as db:
        print("Seeding demo data...")

        # 1. Create Company
        company_id = uuid.uuid4()
        company = Company(
            id=company_id,
            name="Apex Industrial Solutions Pvt. Ltd.",
            legal_name="Apex Industrial Solutions Private Limited",
            slug="apex-industrial",
            email="contact@apexindustrial.io",
            phone="+91 22 4567 8900",
            address="Plot No. 42, MIDC Industrial Area, Andheri East",
            state="Maharashtra",
            country="India",
            gst_number="27AAACA1234A1Z5"
        )
        db.add(company)

        # 2. Create Permissions and Roles
        created_permissions = {}
        for perm_name in ALL_PERMISSIONS:
            perm = Permission(id=uuid.uuid4(), name=perm_name, description=f"Ability to {perm_name.replace(':', ' ')}")
            db.add(perm)
            created_permissions[perm_name] = perm

        await db.flush()

        roles_data = [
            ("Owner", "Full access to everything"),
            ("Finance Manager", "Financial oversight"),
            ("Accountant", "Daily accounting entries"),
            ("Sales Manager", "Sales and CRM"),
            ("Purchase Manager", "Procurement and Inventory"),
            ("Warehouse Manager", "Inventory and Logistics"),
            ("Operations", "General operations"),
            ("Viewer", "Read-only access")
        ]
        roles = {}
        for name, desc in roles_data:
            role = Role(id=uuid.uuid4(), name=name, description=desc)
            if name == "Owner":
                role.permissions = list(created_permissions.values())
            elif name == "Viewer":
                # Give basic view permissions
                role.permissions = [p for n, p in created_permissions.items() if ":view" in n or ":use" in n]
            else:
                # Give most things except management to others for demo purposes
                role.permissions = [p for n, p in created_permissions.items() if "manage" not in n and "delete" not in n]

            db.add(role)
            roles[name] = role

        await db.flush()

        # 3. Create Users
        users_data = [
            ("Rajesh Sharma", "rajesh@apex.io", "Owner"),
            ("Priya Mehta", "priya@apex.io", "Finance Manager"),
            ("Amit Patel", "amit@apex.io", "Accountant"),
            ("Sneha Joshi", "sneha@apex.io", "Sales Manager"),
            ("Rahul Kulkarni", "rahul@apex.io", "Purchase Manager"),
            ("Vikram Singh", "vikram@apex.io", "Warehouse Manager"),
            ("Neha Shah", "neha@apex.io", "Operations"),
            ("Demo Viewer", "demo@smarterp.io", "Viewer")
        ]

        created_users = []
        for name, email, role_name in users_data:
            user = User(
                id=uuid.uuid4(),
                email=email,
                hashed_password=hash_password("Password123"),
                full_name=name,
                is_active=True,
                is_superuser=(role_name == "Owner")
            )
            db.add(user)
            created_users.append(user)

            # Assign role
            ucr = UserCompanyRole(
                user_id=user.id,
                company_id=company_id,
                role_id=roles[role_name].id,
                is_owner=(role_name == "Owner")
            )
            db.add(ucr)

        await db.flush()

        # 4. Create Financial Years
        fys = []
        years = [
            ("2021-22", date(2021, 4, 1), date(2022, 3, 31), True),
            ("2022-23", date(2022, 4, 1), date(2023, 3, 31), True),
            ("2023-24", date(2023, 4, 1), date(2024, 3, 31), True),
            ("2024-25", date(2024, 4, 1), date(2025, 3, 31), True),
            ("2025-26", date(2025, 4, 1), date(2026, 3, 31), True),
            ("2026-27", date(2026, 4, 1), date(2027, 3, 31), False),
        ]

        prev_fy_id = None
        for name, start, end, closed in years:
            fy = FinancialYear(
                id=uuid.uuid4(),
                company_id=company_id,
                name=name,
                start_date=start,
                end_date=end,
                is_closed=closed,
                previous_fy_id=prev_fy_id
            )
            db.add(fy)
            fys.append(fy)
            prev_fy_id = fy.id

            # Setup voucher sequences for each FY
            for v_type in VoucherType:
                db.add(VoucherSequence(
                    company_id=company_id,
                    financial_year_id=fy.id,
                    voucher_type=v_type,
                    last_serial=0
                ))

        current_fy = fys[-1]
        await db.flush()

        # 5. Create Warehouses
        warehouse_names = [
            ("Main Warehouse", "MAIN"),
            ("North Warehouse", "NORTH"),
            ("South Warehouse", "SOUTH"),
            ("Spare Parts Warehouse", "SPARE"),
            ("Returns Warehouse", "RET")
        ]
        warehouses = []
        for name, code in warehouse_names:
            wh = Warehouse(id=uuid.uuid4(), company_id=company_id, name=name, code=code)
            db.add(wh)
            warehouses.append(wh)

        await db.flush()

        # 6. Create Units
        unit_names = ["Nos", "Kg", "Box", "Packet", "Meter", "Litre", "Set"]
        units = {}
        for name in unit_names:
            u = Unit(id=uuid.uuid4(), company_id=company_id, name=name, is_system=True)
            db.add(u)
            units[name] = u

        await db.flush()

        # 7. Create Categories (Stock Groups)
        category_names = ["Electrical", "Hardware", "Industrial Tools", "Fasteners", "Safety Equipment", "Plumbing", "Office Supplies"]
        categories = {}
        for name in category_names:
            sg = StockGroup(id=uuid.uuid4(), company_id=company_id, name=name)
            db.add(sg)
            categories[name] = sg

        await db.flush()

        # 8. Create Stock Items (Representative sample)
        stock_items_data = [
            ("EL-001", "LED Bulb 12W", "Electrical", "Nos"),
            ("EL-002", "LED Bulb 18W", "Electrical", "Nos"),
            ("EL-050", "Copper Wire 1.5mm", "Electrical", "Meter"),
            ("HW-101", "Steel Screw M6", "Hardware", "Box"),
            ("TL-201", "Hammer 500g", "Industrial Tools", "Nos"),
            ("SF-301", "Safety Helmet", "Safety Equipment", "Nos"),
        ]

        items = []
        for code, name, cat, unit in stock_items_data:
            item = StockItem(
                id=uuid.uuid4(),
                company_id=company_id,
                stock_group_id=categories[cat].id,
                unit_id=units[unit].id,
                name=name,
                sku=code,
                current_quantity=Decimal(random.randint(50, 500)),
                average_cost=Decimal(random.randint(100, 2000)),
                reorder_level=Decimal(20)
            )
            db.add(item)
            items.append(item)

        # Add many more items dummy
        for i in range(100, 400):
            item = StockItem(
                id=uuid.uuid4(),
                company_id=company_id,
                stock_group_id=random.choice(list(categories.values())).id,
                unit_id=random.choice(list(units.values())).id,
                name=f"Generic Industrial Item {i}",
                sku=f"IND-{i}",
                current_quantity=Decimal(random.randint(0, 1000)),
                average_cost=Decimal(random.randint(50, 5000)),
                reorder_level=Decimal(10)
            )
            db.add(item)
            items.append(item)

        await db.flush()

        # 9. Create Account Groups
        groups_data = [
            ("Current Assets", AccountNature.ASSET, True),
            ("Fixed Assets", AccountNature.ASSET, True),
            ("Current Liabilities", AccountNature.LIABILITY, True),
            ("Loans (Liability)", AccountNature.LIABILITY, True),
            ("Direct Income", AccountNature.INCOME, True),
            ("Indirect Income", AccountNature.INCOME, True),
            ("Direct Expenses", AccountNature.EXPENSE, True),
            ("Indirect Expenses", AccountNature.EXPENSE, True),
        ]
        groups = {}
        for name, nature, is_prim in groups_data:
            ag = AccountGroup(id=uuid.uuid4(), company_id=company_id, name=name, nature=nature, is_primary=is_prim, is_system=True)
            db.add(ag)
            groups[name] = ag

        await db.flush()

        # 10. Create Ledgers
        ledgers_data = [
            ("SBI Current Account", "Current Assets", LedgerType.BANK),
            ("HDFC Current Account", "Current Assets", LedgerType.BANK),
            ("Petty Cash", "Current Assets", LedgerType.CASH),
            ("Sales", "Direct Income", LedgerType.GENERAL),
            ("Purchases", "Direct Expenses", LedgerType.GENERAL),
            ("Salary", "Indirect Expenses", LedgerType.GENERAL),
            ("Rent", "Indirect Expenses", LedgerType.GENERAL),
            ("Electricity", "Indirect Expenses", LedgerType.GENERAL),
        ]
        ledgers = {}
        for name, group_name, l_type in ledgers_data:
            l = Ledger(
                id=uuid.uuid4(),
                company_id=company_id,
                group_id=groups[group_name].id,
                name=name,
                ledger_type=l_type,
                is_system=True
            )
            db.add(l)
            ledgers[name] = l

        await db.flush()

        # 11. Create Parties (Customers and Suppliers)
        customers = []
        customer_names = ["Bright Electricals", "Om Traders", "Krishna Enterprises", "Shree Hardware", "Mahavir Industries"]
        for name in customer_names:
            l = Ledger(id=uuid.uuid4(), company_id=company_id, group_id=groups["Current Assets"].id, name=name)
            db.add(l)
            p = Party(id=uuid.uuid4(), company_id=company_id, ledger_id=l.id, name=name, is_customer=True)
            db.add(p)
            customers.append(p)

        suppliers = []
        supplier_names = ["Havells Distribution", "Polycab Distributors", "Tata Steel Supply"]
        for name in supplier_names:
            l = Ledger(id=uuid.uuid4(), company_id=company_id, group_id=groups["Current Liabilities"].id, name=name)
            db.add(l)
            p = Party(id=uuid.uuid4(), company_id=company_id, ledger_id=l.id, name=name, is_supplier=True)
            db.add(p)
            suppliers.append(p)

        await db.flush()

        # 12. Generate Transactions (Limited set for speed, but representative)
        # Sales Invoices
        for i in range(1, 51):
            inv_date = current_fy.start_date + timedelta(days=random.randint(0, 90))
            party = random.choice(customers)
            total = Decimal(random.randint(10000, 500000))
            tax = total * Decimal("0.18")
            taxable = total - tax

            invoice = Invoice(
                id=uuid.uuid4(),
                company_id=company_id,
                financial_year_id=current_fy.id,
                party_id=party.id,
                document_type=DocumentType.SALES,
                invoice_number=f"INV/26-27/{str(i).zfill(4)}",
                invoice_date=inv_date,
                status=InvoiceStatus.POSTED,
                taxable_amount=taxable,
                tax_amount=tax,
                total_amount=total
            )
            db.add(invoice)

            # Items
            db.add(InvoiceItem(
                id=uuid.uuid4(),
                invoice_id=invoice.id,
                stock_item_id=random.choice(items).id,
                warehouse_id=random.choice(warehouses).id,
                item_name="Industrial Component",
                quantity=Decimal(10),
                rate=taxable / Decimal(10),
                tax_rate=Decimal(18),
                taxable_amount=taxable,
                tax_amount=tax,
                total_amount=total
            ))

            # Audit log
            db.add(AuditLog(
                id=uuid.uuid4(),
                company_id=company_id,
                user_id=random.choice(created_users).id,
                entity_type="INVOICE",
                entity_id=invoice.id,
                action="POST",
                created_at=datetime.now(timezone.utc) - timedelta(days=random.randint(0, 30))
            ))

        await db.commit()
        print("Demo data seeded successfully!")

if __name__ == "__main__":
    asyncio.run(seed_data())
