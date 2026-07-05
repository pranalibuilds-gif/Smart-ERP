# SmartERP

A professional, modular, keyboard-first ERP system for small to medium businesses.

## Architecture Overview

### Tech Stack
- **Backend**: FastAPI (Python 3.12+), SQLAlchemy 2.0 (Async), PostgreSQL, Pydantic v2.
- **Frontend**: Next.js 15 (App Router), Tailwind CSS, Shadcn UI, Zustand.
- **Database**: PostgreSQL (Mandatory)

### Core Design Principles
1. **Multi-Tenancy**: Mandatory `X-Company-ID` and `X-Financial-Year-ID` headers for all requests. Strict logical isolation between companies.
2. **Event-Driven**: Decoupled modules using internal Domain Events for cross-service triggers (e.g., Low Stock notifications).
3. **Double-Entry Accounting**: `VoucherEntry` is the immutable source of truth. Ledger caches are snapshots for high performance.
4. **Weighted Average Cost (WAC)**: Real-time inventory valuation synchronized with accounting.
5. **Traceability**: Append-only Audit Log with JSON snapshots of all state changes.

## Getting Started

### Prerequisites
- Node.js 20+
- Python 3.12+
- PostgreSQL 15+

### Quick Start (Windows)
I've included batch files to start the servers quickly:
1. **Start Backend**: Run `backend/run_backend.bat`
2. **Start Frontend**: Run `frontend/run_frontend.bat`

### Manual Setup

1. **Setup Database**:
   - Create a database named `smarterp` in PostgreSQL.
   - Update `backend/.env` with your credentials.

2. **Setup Backend**:
   ```bash
   cd backend
   # Install dependencies (using uv or pip)
   uv sync
   # Run migrations
   uv run alembic upgrade head
   # Seed realistic demo data
   uv run python seed_demo_data.py
   # Start server
   uv run uvicorn app.main:app --reload
   ```

3. **Setup Frontend**:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

## Demo Credentials
To explore the system with a pre-populated realistic dataset (Apex Industrial Solutions Pvt. Ltd.):

| Email | Password | Role |
| :--- | :--- | :--- |
| `rajesh@apex.io` | `Password123` | Owner (Full Access) |
| `amit@apex.io` | `Password123` | Accountant |
| `demo@smarterp.io` | `Password123` | Viewer |

## Module Structure
- `app/modules/auth`: Identity, JWT sessions with rotation, and contextual RBAC.
- `app/modules/companies`: Multi-company management and Financial Year lifecycle.
- `app/modules/masters`: Accounting groups, Ledgers, Units, and Stock Items.
- `app/modules/parties`: Customer and Supplier unified management.
- `app/modules/vouchers`: Transactional engine (Accounting & Inventory integration).
- `app/modules/billing`: Sales and Purchase documents with PDF generation.
- `app/modules/inventory`: Multi-warehouse support, Transfers, and Adjustments.
- `app/modules/reports`: Financial statements (P&L, Balance Sheet) and Stock Analytics.
- `app/modules/audit`: Permanent change tracking.
- `app/modules/notifications`: Internal event-driven alert system.
- `app/modules/search`: High-performance universal search index.

## Keyboard Shortcuts & Universal Search
- **Universal Search**: Press `Ctrl + K` (or `Cmd + K`) from anywhere to open the command palette.
- **Navigation**: Search for modules (e.g., "Sales", "Inventory") and jump directly.
- **Action Shortcuts**: Quick access to creating vouchers and ledgers.

## Troubleshooting
- **Login Issues**: If you see "Not Found" or 401 errors, ensure the frontend `.env.local` points to the correct backend URL (default: `http://localhost:8000`).
- **Access Denied (Python)**: If `uv` fails with "Access is denied", deactivate the virtual environment before running `uv sync`.
- **Database Errors**: If migrations fail due to unique constraints, run `uv run python reset_db.py` to clear the state.
- **No Data in Reports**: Ensure you have selected an **Active Company** from the switcher in the sidebar. Reports require an `X-Company-ID` header.

## Project Usage Documentation (PUD)
Detailed functional requirements and user flows are maintained in `PUD.docx`. Key workflows include:
1. **Master Creation**: Accounting Groups -> Ledgers -> Stock Items.
2. **Transactional Flow**: Purchase/Sales Vouchers automatically update Ledgers and Inventory.
3. **Closing**: Financial year closing process with logical balance carrying.

## Recent Fixes
- Fixed `TypeError` in Stock Summary report when data is not yet loaded or missing.
- Synchronized frontend API URL with backend port configuration.
- Resolved dependency issues in backend virtual environment.

## License
Proprietary. All rights reserved.
