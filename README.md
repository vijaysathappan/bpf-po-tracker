# BPF PO-to-Invoice Lifecycle Tracker

An integrated **PO-to-Invoice Lifecycle Tracker** module built inside **Bipolar Factory's (BPF)** self-hosted **Courier Dispatch Management System** using **Python + FastAPI + SQLite + React**. It tracks every **PO-store** (one retail store on one client purchase order) across all 11 lifecycle stages—from PO intake and dispatch serial linking through installation, live onboarding, read-only Zoho Books invoice sync, client invoice submission, and turnaround analytics.

---

## Architecture & Tech Stack (Phase 1)

- **Backend:** **Python 3.13 + FastAPI + Uvicorn** (`sqlite3` with WAL mode + strict foreign keys, `pypdf`, `reportlab`, `Pillow`, `openpyxl`, `httpx`, `python-multipart`).
- **Frontend:** **React 19 + Vite** (WASM-backed Rollup for cross-platform portability) + Apple **San Francisco (`-apple-system`, `SF Pro Text/Display`, `SF Mono`)** typography & **Ocean Sea** executive palette (Desktop Sidebar, Tablet Drawer, Mobile Bottom Bar + Card Views).
- **Database Strategy:** Shared SQLite database (`backend/data/tracker.sqlite`) containing both the existing **Dispatch Core** (`stores`, `shipments`) and the **Lifecycle Tracker** (`pos`, `po_line_items`, `po_stores`, `shipment_links`, `installations`, `holds`, `documents`, `invoices`, `invoice_stores`, `email_templates`, `activity_logs`).
- **Audit & Data Integrity:** Soft-deletes (`deleted_at`) across domain entities and an immutable `activity_logs` audit trail on every mutation.

---

## Phase 1 Iterative Roadmap

| Iteration | Scope | Status |
| :--- | :--- | :--- |
| **Iteration 1** | Foundation, 18-table schema, `@bipolarfactory.com` Email-OTP auth, 5-role RBAC + financial masking, shared Dispatch & Store explorer, Clients/Vendors/Template directory, Admin user management, immutable Audit Log, responsive UI, README & tests | **Complete** |
| **Iteration 2** | Stage 1: Manual PO creation, Landmark PDF parser (`PO_EXTRACTOR_SCRIPT` adapter + built-in `pypdf` parser), CSV bulk import & open-PO migration, PO Directory & Detail view, RBAC financial masking on POs | **Complete** |
| **Iteration 3** | Stages 2–7: Dispatch linking, faulty-device replacement (preserving stage dates), Delivery, Installation assignment, Signed report upload, Live `.eml` tracking (password-redacted), On-Hold manager, View 5 Store Timeline, Apple San Francisco typography & Ocean Sea theme | **Complete** |
| **Iteration 4** | Stage 8 & Claude API: Read-only Zoho Books 15-min sync (OAuth + sandbox feed), `Part {n}` auto-numbering, anti-double-billing, Stage 6/7 gate + Admin override, Unmatched/Conflicts queue, Invoices UI & read-only JSON/CSV API for Claude | **Complete** |
| **Iteration 5** | Stage 9: Admin-configurable client email templates, Landmark Max full-PO 18-column summary table + totals + `- Part {n}` subject, `{Invoice No}-merged.pdf` builder (`pypdf` + `reportlab`), RFC-2822 `.eml` draft packaging & submission recording | **Complete** |
| **Iteration 6** | Dashboard Views 1, 2, 3 (Pipeline + Hold breakdown, PO Summary, Action Lists), Dual Turnaround metrics (`Avg`/`Median`/`Worst` Total vs. Excl. Client Holds), multi-filters, Excel `.xlsx` export (`openpyxl`), restorable off-device backup & full 16-store Section 10 E2E acceptance test | **Complete** |

---

## Quick Start (Python + FastAPI)

### 1. Setup Backend Virtualenv & Frontend Build
```bash
# Python backend (using uv or pip)
uv venv backend/.venv
uv pip install --python backend/.venv/Scripts/python.exe -r backend/requirements.txt

# React frontend
npm --prefix client install
npm run build
```

### 2. Run Production Server (FastAPI + Built React SPA)
```bash
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 4000
```
*(Or via `npm start` on Windows.)*  
On Linux / Jetson:
```bash
backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 4000
```
Open **`http://localhost:4000`**.

### 3. Development Mode (Hot Reload)
- Terminal 1 (FastAPI): `backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --reload --port 4000`
- Terminal 2 (Vite UI): `npm --prefix client run dev` (proxies `/api` to port `4000`)

### 4. Run Automated Tests (`pytest`)
```bash
backend/.venv/Scripts/python.exe -m pytest backend/tests -v
```

### 5. Nightly Off-Device Backup (Jetson / Windows Task Scheduler)
```bash
backend/.venv/Scripts/python.exe backend/scripts/backup.py
```
Set `BACKUP_DIR` to your Google Drive / `rclone` sync folder. Uses SQLite `VACUUM INTO` for a hot, restorable DB snapshot plus copies `backend/uploads/`.

---

## Docker & Vercel CI/CD Deployment

### 1. Run with Docker / Docker Compose (Recommended for Persistent Jetson or VPS Hosting)
```bash
cp .env.example .env
docker compose up --build -d
```
- Multi-stage [Dockerfile](Dockerfile) builds the React SPA (`node:22-alpine`) and packages it into a non-root `python:3.13-slim` FastAPI container with `/api/health` healthcheck.
- [docker-compose.yml](docker-compose.yml) persists `backend/data/`, `backend/uploads/`, and `backend/backups/` across restarts.

### 2. Deploy to Vercel (React Static + FastAPI Serverless)
- [vercel.json](vercel.json) builds `client/dist` and routes `/api/*` to [api/index.py](api/index.py) using root [requirements.txt](requirements.txt).
- When `VERCEL=1`, [config.py](backend/app/config.py) automatically redirects SQLite & uploads to `/tmp/bpf-tracker` and disables the infinite 15-minute scheduler loop.
- > **Production Persistence Note:** Vercel serverless `/tmp` storage is ephemeral across cold starts. Use Vercel for UI previews/demos or configure `ZOHO_*` & external storage; for persistent SQLite + local file uploads, run the Docker container on BPF's office Jetson or a persistent VM.

### 3. GitHub Actions CI/CD ([ci-cd.yml](.github/workflows/ci-cd.yml)) & Required Secrets
- **Every Push / PR to `main`:** Runs `pytest backend/tests -v` and `npm --prefix client run build`.
- **Push to `main`:** Builds and pushes the multi-stage Docker image to `ghcr.io/<owner>/<repo>:latest`.
- **Vercel Preview (PR) & Production (`main`):** Runs automatically when repository secrets `VERCEL_TOKEN`, `VERCEL_ORG_ID`, and `VERCEL_PROJECT_ID` are set, and syncs runtime secrets (`MISTRAL_API_KEY`, `MISTRAL_OCR_MODEL`, `MISTRAL_EXTRACT_MODEL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_APP_PASSWORD`, `GMAIL_SENDER_ADDRESS`, `ZOHO_CLIENT_ID`, `ZOHO_CLIENT_SECRET`, `ZOHO_REFRESH_TOKEN`, `ZOHO_ORG_ID`, `CLAUDE_READ_API_KEY`, `EXPOSE_DEV_OTP`) into Vercel if configured in GitHub Secrets.
- **Local Secrets:** Add your keys directly to `.env` in the project root (`MISTRAL_API_KEY`, Gmail `SMTP_*`, `ZOHO_*`). `.env` is gitignored and loaded automatically by [config.py](backend/app/config.py).

---

## Seeded Test Accounts (Email-OTP Auth)

Only `@bipolarfactory.com` accounts are permitted to request OTPs. In development mode (`EXPOSE_DEV_OTP != 'false'`), the 6-digit OTP is previewed directly in the UI for frictionless local testing.

| Role | Email | Sees PO / Invoice Values? | Permissions |
| :--- | :--- | :---: | :--- |
| **Admin** | `vimal@bipolarfactory.com` | Yes | Full access, user/role management, templates, vendors, overrides, backups, audit logs |
| **Operations** | `dispatch@bipolarfactory.com` | **No (Masked)** | Create/import POs, link shipments/replacements, assign installs, holds |
| **Support** | `support@bipolarfactory.com` | **No (Masked)** | Mark installed, upload signed reports, mark live, holds |
| **Accounts** | `accounts@bipolarfactory.com` | Yes | Zoho sync, manual invoice linking, email/PDF drafts, Stage 9 submission, audit logs |
| **Management** | `leadership@bipolarfactory.com` | Yes | Read-only executive access across all views & audit logs |

---

## Project Structure

```
purchase_order/
├── README.md
├── package.json
├── backend/
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── scripts/
│   │   └── backup.py             # Off-device SQLite VACUUM INTO + uploads snapshot
│   ├── app/
│   │   ├── main.py               # FastAPI app factory, 15-min Zoho sync lifespan & SPA static serving
│   │   ├── config.py             # Environment settings
│   │   ├── db.py                 # sqlite3 WAL + foreign-key connection helper
│   │   ├── schema.py             # Complete 18-table Phase 1 schema
│   │   ├── seed.py               # Idempotent BPF seed data
│   │   ├── deps.py               # Bearer token, RBAC & Claude X-API-Key dependencies
│   │   ├── errors.py             # Unified ApiError JSON responses
│   │   ├── sanitize.py           # Role-based financial field masking
│   │   ├── services/
│   │   │   ├── audit.py          # Immutable ActivityLog & soft-delete helpers
│   │   │   ├── auth_service.py   # OTP lifecycle & session verification
│   │   │   ├── po_extractor.py   # Landmark PDF parser (pypdf / po_extractor.py) & CSV migration
│   │   │   ├── po_service.py     # Atomic PO creation, listing & detail queries
│   │   │   ├── lifecycle_service.py # Stages 2–7, holds, replacement & View 5 timeline
│   │   │   ├── zoho_sync_service.py # Read-only Zoho Books sync, matching & anti-double-billing
│   │   │   ├── email_template_service.py # Template CRUD, merged PDF, .eml packager & Stage 9
│   │   │   ├── dashboard_service.py # Views 1–3, Dual Turnaround metrics & openpyxl Excel export
│   │   │   └── backup_service.py # Restorable DB & upload snapshot service
│   │   └── routes/               # auth, dispatch, pos, po_stores, invoices, templates, dashboard, claude, users, audit
│   └── tests/
│       └── test_phase1_complete.py # Full Phase 1 pytest suite (Iterations 1–6 & Section 10 16-store E2E)
└── client/
    ├── index.html
    ├── vite.config.js
    └── src/
        ├── App.jsx
        ├── index.css             # Apple San Francisco typography + Ocean Sea responsive design system
        ├── api/client.js
        └── components/           # LoginScreen, AppShell, OverviewHome, DashboardHub, PurchaseOrders, PoIntakeModal, PoDetailView, LifecycleBoard, StoreTimelineView, StageActionModals, InvoicesBoard, SubmissionEmailModal, TemplateEditorModal, DispatchDirectory, VendorsClients, UsersAdmin, AuditTrail
```
