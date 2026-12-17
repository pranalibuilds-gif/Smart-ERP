# SmartERP

SmartERP is a keyboard-first business accounting and inventory application. It pairs a Next.js App Router frontend with a FastAPI API and PostgreSQL database.

## Architecture

- **Frontend:** Next.js, React, TypeScript, Tailwind CSS, and a centralized typed fetch client.
- **Backend:** Python 3.12+, FastAPI, Pydantic, SQLAlchemy, and Alembic.
- **Database:** PostgreSQL 17 (PostgreSQL 16+ is also suitable for local development).
- **Authentication and tenancy:** JWT bearer tokens; every company workspace request includes `X-Company-ID`, and the API verifies company ownership.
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

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `F1` | Open company selection / switch workspace |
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
