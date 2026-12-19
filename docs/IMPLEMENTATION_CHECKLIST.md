# RamAIn Growth Engine — Implementation Checklist

## Phase 1 — Foundation
- [x] Initialize Git repository and directory layout
- [x] Create `.env.example`, `.gitignore`, `docs/ARCHITECTURE.md`
- [x] Backend FastAPI core (`config`, `logging`, `security`, `rate_limit`, `database`, `health`)
- [x] Complete SQLAlchemy 2.x models for all 25 domain tables
- [x] Alembic migrations + Supabase PostgreSQL RLS & FTS SQL migration
- [x] Auth endpoints (Register, Login, Me, Team management, Supabase JWT exchange)
- [x] Next.js App Router + Tailwind + reusable UI design system + sidebar layout

## Phase 2 — Company Discovery Engine
- [x] Domain normalization & duplicate detection
- [x] Single URL / Batch URL import
- [x] CSV upload & validation parser
- [x] Discovery search filters (industry, country, keywords, size, internal & Apollo)
- [x] Discovery page UI with import tabs and history

## Phase 3 — Operational Problem Intelligence Engine
- [x] `robots.txt`-respecting public website crawler (`httpx` + `BeautifulSoup`)
- [x] Multi-page extraction (home, about, services, careers, jobs, case studies, leadership)
- [x] Evidence store (source URL, excerpt, page type, hash, timestamp)
- [x] Operational signal detector (insurance portals, AP/invoices, mortgage loans, healthcare RCM, legacy systems, repetitive hiring)
- [x] RamAIn use-case mapper + missing information reporter
- [x] Background job runner + synchronous option + job status tracking
- [x] Company Research workspace UI (`/research` & `/companies/[id]`)

## Phase 4 — Lead Qualification & Scoring
- [x] Configurable scoring engine (30/20/15/15/10/10 default weights)
- [x] Explainable score breakdown + missing evidence
- [x] Human score override + append-only `lead_scores` audit trail
- [x] Priority categorization (High 75–100, Medium 50–74, Low <50)
- [x] Automatic recalculation when new evidence/contacts are added
- [x] Leads page UI (`/leads`)

## Phase 5 — Decision-Maker Discovery
- [x] Workflow-to-title relevance engine
- [x] Public team/leadership page extractor (no fabrication, no LinkedIn scraping)
- [x] Manual & CSV contact management + verification statuses
- [x] Apollo selective people search & credit-guarded enrichment
- [x] Contacts page UI (`/contacts`)

## Phase 6 — AI-Assisted Outreach Engine
- [x] Evidence-grounded outreach generator (email subject, body, LinkedIn intro, follow-up, targeting rationale)
- [x] Optional LLM enhancement with deterministic zero-cost fallback
- [x] Human review, edit, approve, copy-to-clipboard, mark sent, reply tracking
- [x] Outreach page UI (`/outreach`)

## Phase 7 — Sales Pipeline, CRM & Automation
- [x] 14-stage CRM pipeline with Kanban & Table views (`/pipeline`)
- [x] Deals, tasks/follow-up reminders, notes, disqualification reasons
- [x] Adapter pattern integrations: Apollo, Clay, HubSpot, n8n, PostHog
- [x] Outbound & inbound n8n webhooks + importable n8n workflow definitions
- [x] Integrations management & credit usage UI (`/integrations`)

## Phase 8 — Analytics, Reports & Settings
- [x] Real-data Acquisition Dashboard with Recharts visualizations (`/`)
- [x] Reports page with funnel, source, industry, and CSV exports (`/reports`)
- [x] Settings page: profile, team/RBAC, ICP config, industries, scoring weights, notifications (`/settings`)
- [x] PostHog analytics integration (no PII)

## Phase 9 — Testing & Production Readiness
- [x] Pytest suite (mocked external APIs, zero credit spend)
- [x] Vitest frontend unit tests
- [x] Playwright end-to-end test spec
- [x] Dockerfiles, Docker Compose, Deployment & Operations docs
- [x] Final verification pass
