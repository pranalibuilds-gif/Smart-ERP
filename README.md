# SmartERP

SmartERP is a keyboard-first business accounting and inventory application. It pairs a Next.js App Router frontend with a FastAPI API and PostgreSQL database.

## Architecture

- **Frontend:** Next.js, React, TypeScript, Tailwind CSS, and a centralized typed fetch client.
- **Backend:** Python 3.12+, FastAPI, Pydantic, SQLAlchemy, and Alembic.
- **Database:** PostgreSQL 17 (PostgreSQL 16+ is also suitable for local development).
- **Authentication and tenancy:** JWT bearer tokens; every company workspace request includes `X-Company-ID`, and the API verifies active company membership.
- **Documents:** ReportLab invoice PDFs and OpenPyXL report workbooks.

The browser stores the access token and selected company in local storage. API calls go through `frontend/src/lib/api.ts`; set `NEXT_PUBLIC_API_URL` rather than hard-coding the API URL in a page or component.

## Accounting and inventory invariants

- Accounting vouchers post balanced debit/credit entries as a single transaction.
- Posted vouchers are not edited or deleted. Corrections use credit/debit notes or admin-only reversal vouchers.
- Inventory is valued by FIFO layers. Opening stock is represented by its initial dated layer.
- Sales cannot consume more stock than is available; the backend remains authoritative for quantity, tax, and accounting calculations.
- Monetary and quantity values use fixed-precision Decimal values in the API and database. Frontend totals are previews only.
- Ledger, inventory, and report queries are scoped to the active company.

## SmartERP v2 capabilities

- **GST compliance:** Intra-state CGST/SGST and inter-state IGST posting, GST register and ITC summary reports, Excel exports, and GST-aware invoice PDFs.
- **Banking and reconciliation:** CSV bank statement imports with duplicate detection, statement matching, BRS summaries, and cheque/PDC lifecycle tracking.
- **Pre-billing sales:** Non-posting quotations, estimates, and proforma invoices with draft/approval lifecycle and conversion into a posted sales invoice.

The v2 API route groups include `/api/v1/reports` and `/api/v1/exports` for GST reporting, `/api/v1/banking` for statements and cheques, and `/api/v1/sales-documents` for pre-billing workflows. Company and ledger state codes enable GST supply-place determination. Pre-billing documents do not affect accounting or stock until conversion.

## SmartERP v3 — Phase 14

- **Company memberships and scoped RBAC:** Each company has active or invited members with `OWNER`, `ACCOUNTANT`, `BILLING_OPERATOR`, or `VIEWER` roles. Permissions are resolved against the selected company; existing company owners are backfilled as `OWNER` memberships.
- **Member management:** `/api/v1/members` lists active and pending members. Owners can invite by email, update roles, and revoke access; invitees accept at `/api/v1/members/invitations/{membership_id}/accept`. A company must retain at least one active owner.
- **Audit log API:** `/api/v1/audit-logs` provides company-scoped, filterable, read-only audit events to owners and accountants.

The Phase 14 migration is reversible. Invitation records are persisted; the email outbox is available for invoice delivery.

## SmartERP v3 — Phase 15

- **Multi-warehouse inventory:** Every company gets a default `Main Warehouse`; existing stock layers and inventory movements are backfilled to it. Stock-in, stock-out, opening stock, sales, and purchase lines resolve omitted warehouse IDs to the default.
- **Warehouse-scoped FIFO:** Sales and stock adjustments can select a warehouse, and FIFO only consumes layers at that location. Warehouse APIs are under `/api/v1/inventory/warehouses`.
- **Stock transfers:** `/api/v1/inventory/transfers` creates a `STOCK_TRANSFER` voucher and moves source FIFO cost slices into destination layers without ledger entries or P&L impact.
- **Warehouse stock summary:** `/api/v1/reports/stock-summary?warehouse_id=...` filters stock balances by location; omitting the filter returns company-wide totals.

## SmartERP v3 — Phase 16

- **Recurring vouchers:** Create company-scoped PAYMENT, RECEIPT, CONTRA, and JOURNAL templates with balanced, company-validated ledger entries.
- **Explicit run control:** Run one due template with `POST /api/v1/recurring-templates/{id}/run` or due active templates with `POST /api/v1/recurring-templates/run-due`; no scheduler or background service is required.
- **Safe date advancement:** Weekly, monthly, quarterly, and yearly schedules advance deterministically with month-end clamping. Posting and schedule advancement commit atomically, and runs outside the financial year are rejected.
- **Management API:** Create/list/get/update recurring templates under `/api/v1/recurring-templates`; reads require `reports:read`, while create/update/run require `voucher:accounting`.

## SmartERP v3 — Phase 17

- **Transactional email outbox:** Invoice email requests persist in PostgreSQL and return without waiting for SMTP. The CLI worker claims pending messages with `FOR UPDATE SKIP LOCKED`, renders invoice PDFs on demand, tracks attempts, and marks exhausted messages `FAILED`.
- **Email delivery configuration:** Delivery is disabled by default (safe for development). Configure `EMAIL_BACKEND=smtp`, `SMTP_HOST`, `SMTP_FROM_EMAIL`, and optional SMTP credentials/TLS settings to enable SMTP delivery.
- **Local provider modes:** Use `EMAIL_BACKEND=mock` for non-network test delivery or leave it `disabled`; disabled messages record explicit delivery failures for retry/inspection.
- **Worker command:** Run `python -m app.cli send-emails --limit 20` from `backend/` to process a bounded batch. Run multiple workers safely; rows are locked while processed.
- **Global search:** `GET /api/v1/search?q=...&limit=5` searches active-company ledgers, stock items, vouchers, and sales documents and returns normalized navigation results. Queries require at least two characters.
- **Outbox inspection:** `GET /api/v1/exports/outbox` is available to company owners and accountants.

## SmartERP v3 — Phase 18

- **Global command palette:** `Ctrl+K` / `Cmd+K` opens a debounced company search across ledgers, stock items, vouchers, and sales documents; arrow keys and Enter navigate directly to results. Existing F1, F5–F9, Alt+B/P/T/R, Ctrl+S, and Esc shortcuts remain available.
- **Team and audit UI:** `/settings/team` manages membership and filters audit events; owner-only membership mutations and owner/accountant audit access mirror backend permissions.
- **Warehouse workflows:** `/inventory/warehouses` manages locations and posts stock transfers. Stock Summary accepts a selected `warehouse_id`; inventory stock-layer and movement API helpers accept the same filter.
- **Recurring vouchers:** `/vouchers/recurring` creates and edits schedules, pauses/resumes templates, and explicitly runs one or all due schedules.
- **Email outbox UI:** `/exports/outbox` shows delivery state, attempts, and last error to owners/accountants.
- **Dashboard:** Position KPIs include receivables, payables, cash/bank, closing stock, and low-stock alerts, with links to v3 workflows.
- **v3 API groups:** `/api/v1/members`, `/api/v1/audit-logs`, `/api/v1/inventory/warehouses`, `/api/v1/inventory/transfers`, `/api/v1/recurring-templates`, `/api/v1/search`, and `/api/v1/exports/outbox`.

## Run locally

### Backend

1. Start PostgreSQL and create an empty `smarterp` database.
2. In PowerShell:

   ```powershell
   cd backend
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -e .
   Copy-Item .env.example .env
   ```

3. Edit `backend/.env` with the PostgreSQL URL and a unique `SECRET_KEY`. Apply migrations and start the API:

   ```powershell
   alembic upgrade head
   uvicorn app.main:app --reload
   ```

   To enable invoice email delivery, also configure the `EMAIL_BACKEND` and `SMTP_*` settings described above. Keep the backend worker running separately with `python -m app.cli send-emails --limit 20`; schedule or supervise this command with the deployment's process manager.

   The API is at `http://127.0.0.1:8000`; OpenAPI docs are at `/docs`, and database readiness is at `/health`.

### Frontend

In another PowerShell window:

```powershell
cd frontend
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Open `http://localhost:3000`. Update `NEXT_PUBLIC_API_URL` in `frontend/.env.local` if the API runs at a different URL. CORS origins are configurable through `CORS_ORIGINS` in the backend environment.

### Docker Compose

From the repository root, copy `.env.example` to `.env`, replace `SECRET_KEY` with a random value, then run:

```powershell
docker compose up --build
```

Compose starts PostgreSQL, runs Alembic migrations before starting FastAPI, then starts the frontend. The default database credentials and fallback signing key are for local development only; override them before any shared or deployed use. If a database already occupies port `5432`, change the published port in `docker-compose.yml`.

## Validation

```powershell
cd backend
python -m pytest -q
alembic check
```

```powershell
cd frontend
npm run lint
npm run typecheck
npm run build
```

`npm run dev` starts the Next.js development server; stop it with `Ctrl+C` when finished. Run the backend API and PostgreSQL in separate terminals/processes. For isolated local PostgreSQL test clusters, stop the cluster cleanly with `pg_ctl stop -m fast` after tests.

The email worker is a separate one-shot CLI process; run it repeatedly or under your process manager after setting `EMAIL_BACKEND` and, for SMTP, the `SMTP_*` settings. Docker Compose passes those environment settings to the API container; run the worker command from the backend image or a separately configured backend environment.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `F1` | Open company selection / switch workspace |
| `Ctrl+K` / `Cmd+K` | Open global company search |
| `F5` | New payment voucher |
| `F6` | New receipt voucher |
| `F7` | New journal voucher (select Contra from the type menu) |
| `F8` | New sales invoice |
| `F9` | New purchase bill |
| `Alt+B` | Balance sheet |
| `Alt+P` | Profit & Loss |
| `Alt+T` | Trial balance |
| `Alt+R` | Stock summary |
| `Ctrl+S` | Submit the active form |
| `Enter` | Move to the next input in a form |
| `Esc` | Close an open dialog or navigate back |

Keyboard shortcuts do not replace backend validation. Always review the posted voucher and report values returned by the API.
