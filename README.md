# RamAIn Growth Engine

Production-grade B2B Customer Discovery, Operational Problem Intelligence, Lead Qualification, AI-Assisted Outreach, and CRM Pipeline platform built for **RamAIn**.

RamAIn provides AI employees that operate computers and existing business software through UI interactions—automating repetitive workflows (insurance portals, underwriting support, supplier invoices/AP, mortgage loan processing, healthcare RCM, and multi-system administrative operations) without replacing legacy systems.

---

## Core Capabilities

1. **Company Discovery Engine** (`/discovery`): Batch URL import, CSV upload, manual entry, internal search, and credit-guarded Apollo company search with automatic domain normalization and duplicate prevention.
2. **Operational Problem Intelligence** (`/research`, `/companies/[id]`): `robots.txt`-respecting public website crawler (`httpx` + `BeautifulSoup`) that stores **Observed Evidence** (exact URL + excerpt) strictly separately from **Operational Signal Hypotheses** and RamAIn use-case mappings. Works 100% deterministically with zero paid AI APIs, with optional OpenAI enhancement.
3. **Explainable Lead Scoring** (`/leads`): Configurable weights (default 30/20/15/15/10/10), Priority tiers (High 75–100, Medium 50–74, Low <50), missing evidence alerts, human overrides, and append-only `lead_scores` audit history.
4. **Decision-Maker Discovery** (`/contacts`): Workflow-specific title recommendations, public leadership extraction, manual/CSV contact management, verification statuses, and selective Apollo people search.
5. **Human-Reviewed Outreach Engine** (`/outreach`): Evidence-cited email, LinkedIn intro, and follow-up drafts with mandatory human approval before manual sending and reply/meeting tracking.
6. **14-Stage CRM Pipeline** (`/pipeline`): Kanban and Table views across all 14 stages (`discovered` → `won`/`lost`/`disqualified`), deal values, follow-up reminders, and HubSpot synchronization.
7. **Integrations & Credit Governance** (`/integrations`): Adapter architecture for **Apollo**, **Clay** (webhooks + CSV workflow), **HubSpot CRM v3**, **n8n Community Edition**, and **PostHog** (PII-free analytics).
8. **Live Analytics & Reports** (`/`, `/reports`, `/settings`): Real database KPIs, Recharts funnels/trends, ICP/scoring configuration, RBAC team management, and CSV exports.

---

## Quick Start (Local Development — Zero External Keys Required)

### 1. Environment Setup

```bash
cp .env.example .env
```

By default in local development without Docker Postgres, FastAPI uses `sqlite+aiosqlite:///./ramain_dev.db` automatically so you can run the entire platform immediately. For PostgreSQL/Supabase, set `DATABASE_URL` and `DATABASE_SYNC_URL` in `.env`.

### 2. Run the Backend (FastAPI)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

API documentation is available at `http://localhost:8000/docs` and health check at `http://localhost:8000/health`.

### 3. Run the Frontend (Next.js)

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000/signup` to create your first workspace (provisions US ICP defaults, 14 pipeline stages, scoring weights, and integration rows automatically).

### 4. Run with Docker Compose (PostgreSQL + Backend + Frontend + n8n)

```bash
docker compose up -d --build
```

---

## Optional Third-Party Integration Setup

The application remains fully operational when optional providers are disconnected.

- **Supabase**: Set `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`, and PostgreSQL `DATABASE_URL` / `DATABASE_SYNC_URL`. Apply `supabase/migrations/202612190001_initial_rls_and_fts.sql` for Row Level Security and full-text search indexes.
- **Apollo**: Set `APOLLO_API_KEY` and `APOLLO_DAILY_CREDIT_LIMIT`. Restricted free-tier endpoints degrade gracefully with manual CSV guidance.
- **Clay**: Export qualified leads from `/integrations` or configure `CLAY_WEBHOOK_URL` / `CLAY_WEBHOOK_SECRET` for Table Webhook push and inbound `/api/v1/webhooks/clay/{team_id}` callbacks.
- **HubSpot**: Set `HUBSPOT_ACCESS_TOKEN` (Private App token with CRM Company/Contact/Deal scopes). Sync manually from Company/Integrations pages with domain/email duplicate checks.
- **n8n**: Import workflows from `n8n/workflows/` into n8n Community Edition (`http://localhost:5678`) and set `N8N_WEBHOOK_BASE_URL` and `N8N_WEBHOOK_SECRET`.
- **PostHog**: Set `POSTHOG_API_KEY` and `NEXT_PUBLIC_POSTHOG_KEY` (all personal contact fields and email contents are stripped before sending).

---

## Running Automated Tests

All automated tests run hermetically with mocked external APIs (`respx`) so zero Apollo/Clay/OpenAI credits are consumed.

```bash
# Backend Pytest suite
cd backend && .venv/bin/pytest -v

# Frontend Vitest unit tests
cd frontend && npm test

# Frontend production typecheck & build
cd frontend && npm run build

# End-to-end Playwright suite (with backend & frontend running)
cd frontend && npm run test:e2e
```

---

## Documentation

- [System Architecture](docs/ARCHITECTURE.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [Deployment & Cost Alternatives](docs/DEPLOYMENT.md)
- [n8n Setup Guide](n8n/README.md)
- [Implementation Checklist](docs/IMPLEMENTATION_CHECKLIST.md)
