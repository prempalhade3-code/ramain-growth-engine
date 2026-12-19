# RamAIn Growth Engine — System Architecture

## 1. Architectural Philosophy

RamAIn Growth Engine is designed for a lean B2B growth / GTM team targeting operations-heavy US enterprises (Insurance, Financial Services, Pharma/Healthcare Operations, and Enterprise Operations).

Core design principles:
1. **Evidence-First Intelligence**: Raw observed facts (`evidence` table with source URL, exact excerpt, timestamp) are strictly separated from AI/heuristic interpretations (`operational_signals` table with confidence and missing info).
2. **Zero-Budget & Graceful Degradation**: Every core workflow (company discovery via URL/CSV, permitted public web research, deterministic NLP operational signal extraction, configurable lead scoring, contact management, tailored outreach drafting, internal CRM pipeline, and reporting) works without paid API keys or external SaaS subscriptions.
3. **Credit-Guarded Integrations**: External providers (Apollo, Clay, HubSpot, n8n, PostHog) sit behind a unified adapter interface (`backend/app/integrations/base.py`) with explicit usage caps, deduplication checks, and audit logs.
4. **Backend-Owned Business Logic**: n8n orchestrates triggers, schedules, and notifications, while all domain rules, scoring, state transitions, and persistence live in the FastAPI backend.

---

## 2. High-Level Component Diagram

```
+-------------------------------------------------------------------+
|                     Next.js 15 App Router UI                      |
|  Dashboard | Discovery | Research | Leads | Contacts | Outreach   |
|  Pipeline (Kanban/Table) | Integrations | Settings | Reports      |
|  TanStack Query + Tailwind + shadcn-style UI + Recharts + PostHog |
+---------------------------------+---------------------------------+
                                  | HTTPS / JSON (JWT Auth)
                                  v
+-------------------------------------------------------------------+
|                        FastAPI Backend (/api/v1)                  |
|  Auth & RBAC | Discovery | Intelligence Engine | Scoring Engine   |
|  Contact Engine | Outreach Generator | CRM Pipeline | Reports     |
|  Background Job Runner | Rate Limiter | Structured Logging        |
+----------------+---------------------------------+----------------+
                 |                                 |
                 v                                 v
+---------------------------------+   +-----------------------------+
|      PostgreSQL / Supabase      |   |   Integration Adapters      |
|  - Core Relational Tables       |   |  - Apollo (API + credits)   |
|  - Full-Text Search (tsvector)  |   |  - Clay (Webhook + CSV)     |
|  - Row Level Security (RLS)     |   |  - HubSpot (CRM v3 API)     |
|  - Immutable Score & Audit Logs |   |  - n8n (HMAC Webhooks)      |
+---------------------------------+   |  - PostHog (No-PII events)  |
                                      +-----------------------------+
```

---

## 3. Repository Layout

```
ramain-growth-engine/
├── backend/
│   ├── alembic/                 # Database migrations
│   ├── app/
│   │   ├── api/v1/              # Modular FastAPI routers
│   │   ├── core/                # Config, security, logging, rate-limit, deps
│   │   ├── db/                  # SQLAlchemy async session, base, seed/init
│   │   ├── integrations/        # Adapter pattern (apollo, clay, hubspot, n8n, posthog)
│   │   ├── models/              # SQLAlchemy 2.x ORM models (23+ tables)
│   │   ├── schemas/             # Pydantic v2 request/response schemas
│   │   ├── services/            # Domain engines (discovery, research, scoring, outreach, crm)
│   │   └── main.py              # FastAPI entrypoint
│   ├── tests/                   # Pytest unit & integration tests (mocked providers)
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── app/                 # Next.js App Router pages (10 core pages + auth)
│   │   ├── components/          # Reusable UI primitives, sidebar, charts, Kanban, dialogs
│   │   ├── lib/                 # API client, Supabase client, PostHog, types, utils
│   │   └── test/                # Vitest unit tests
│   ├── e2e/                     # Playwright end-to-end tests
│   ├── Dockerfile
│   └── package.json
├── n8n/
│   └── workflows/               # Importable n8n Community Edition JSON workflows
├── supabase/
│   └── migrations/              # Supabase SQL schema + RLS policies + FTS indexes
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DATABASE_SCHEMA.md
│   ├── DEPLOYMENT.md
│   └── IMPLEMENTATION_CHECKLIST.md
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## 4. Database Schema & Entity Relationships

All core tables use UUID primary keys, `created_at`/`updated_at` timestamps, and `team_id` scoping for multi-user team isolation and Supabase RLS:

- **Identity & Teams**: `users`, `teams`, `team_members`
- **ICP & Scoring Config**: `icp_profiles`, `scoring_configs`
- **Discovery & Companies**: `companies`, `company_sources` (unique normalized `domain` per team)
- **Intelligence & Evidence**: `research_jobs`, `evidence`, `operational_signals`
- **Qualification & Audit**: `leads`, `lead_scores` (append-only score history)
- **Decision Makers**: `contacts`
- **Outreach**: `outreach_campaigns`, `outreach_drafts`, `outreach_activities`
- **Pipeline & CRM**: `pipeline_stages`, `deals`, `tasks`, `notes`
- **Integrations & Automation**: `integrations`, `integration_sync_logs`, `workflow_runs`, `notifications`, `audit_logs`

---

## 5. Security & Compliance Controls

1. **Authentication**: Verifies Supabase JWT (`SUPABASE_JWT_SECRET` / JWKS) when configured, or local HS256 JWT in self-hosted mode. Service role key is strictly backend-only.
2. **RBAC & Tenant Isolation**: Every query filters by `team_id` from verified membership; Supabase RLS policies enforce `team_members` membership at the database layer.
3. **Ethical Web Research**: Public web fetcher respects `robots.txt`, enforces request timeouts and max page limits, avoids login walls/CAPTCHAs, and never scrapes LinkedIn.
4. **Data Provenance & PII Safety**: Contacts store source and verification status (`unverified`, `source_verified`, `user_verified`). PostHog events strip emails, names, and outreach text.
5. **Webhook Security**: Inbound n8n and Clay webhooks validate `X-RamAIn-Signature` HMAC-SHA256 headers when configured.
