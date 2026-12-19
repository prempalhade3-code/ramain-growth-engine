# RamAIn — Complete Platform Documentation, Technical Architecture & User Manual

> **Document Scope:** Code-verified technical architecture, database schema, API reference, integration guide, user manual, and manual QA testing plan for the **RamAIn** platform (`ramain-growth-engine`).
> **Verification Rule:** Every route, table, column, formula, integration status, and workflow described here is verified directly from the actual source code in `/Users/prempalhade/.gemini/antigravity/scratch/ramain-growth-engine`. No secrets, API keys, passwords, or private credentials are included.

---

## 1. Executive Summary

**RamAIn** (internally named `RamAIn Growth Engine` in backend configuration) is a full-stack B2B customer acquisition, company research, prospect qualification, and CRM pipeline platform built specifically for RamAIn's go-to-market (GTM) team.

RamAIn itself builds AI employees that operate browsers and existing desktop/web business software through user-interface interactions (clicking, typing, navigating portals, processing documents, transferring data between systems) without requiring legacy systems to be replaced or have modern APIs.

This platform solves a specific GTM problem: **identifying real companies that have evidence of repetitive, manual, computer-based operational workflows** rather than blasting generic outreach to every company in an industry. It combines:

- **Company Discovery** (free public directories: Texas Department of Insurance/Socrata, Wikidata, SEC EDGAR; optional Apollo company search; plus manual URL and CSV imports).
- **Deep Company Research** (robots.txt-aware public website crawling with SSRF protection, optional Playwright rendering, ATS/job-posting ingestion, and strict separation between observed facts and inferred hypotheses).
- **Dual Scoring & Qualification** (a 100-point **Research Fit Score**, a separate 100-point **Account Fit Score** + **Buying Intent Score**, and a 100-point **Lead Score** with configurable weights and append-only audit history).
- **Decision-Maker & Contact Management** (manual entry, CSV import, Apollo people search/reveal, workflow-based title recommendations, and suppression lists).
- **Evidence-Grounded Outreach** (draft generation with version history, mandatory human approval, optional mock sending, and disabled-by-default live email sending).
- **Reply Intelligence & Meeting Tracking** (deterministic regex-based reply classification across 13 classes, recommended next actions, and manual meeting scheduling).
- **CRM Sales Pipeline** (14-stage Kanban and Table board, deals, tasks, and notes).
- **Analytics, Reports & Integrations** (real-database dashboard metrics, CSV-injection-safe exports, optional Apollo, Clay, HubSpot, n8n, PostHog, Email, and Calendar adapters).

---

## 2. RamAIn Business Model

### Who Uses This Platform
- **Founders / GTM Leaders:** Monitor funnel health, configure Ideal Customer Profile (ICP) criteria and scoring weights, approve high-value prospects, and export reports.
- **Growth / Research Operators:** Discover target companies, run and review deep web research, validate `DIRECT` vs `INDIRECT` vs `HYPOTHESIS` evidence, and qualify accounts.
- **Sales Development Representatives (SDRs):** Manage leads and contacts, generate and edit evidence-grounded outreach drafts, log replies, schedule meetings, and move prospects through the sales pipeline.
- **Administrators:** Manage team members and roles (`admin`, `growth_lead`, `sdr`, `viewer`), configure optional third-party integrations, and review sync logs.

### Initial Target Market (Hardcoded Defaults in `bootstrap.py`)
The default ICP profile (`RamAIn US Core ICP`) prioritizes **United States** organizations across four tiers:
1. **Priority 1 — Insurance:** Insurance Brokerages, Managing General Agents (MGAs), Insurance Carriers (`pc_carrier`), Third-Party Administrators (TPAs), Insurance Operations / Claims Management.
2. **Priority 2 — Financial Services:** Mortgage Lenders, Mortgage Servicing, Financial Operations, Loan Processing.
3. **Priority 3 — Pharma & Healthcare Operations:** Pharmaceutical Commercial Operations, Healthcare Administration, Revenue-Cycle Management (RCM).
4. **Priority 4 — Enterprise Operations:** Procurement, Logistics & Freight, Marketplaces, Accounts Payable Teams.

### Core Principle
**Industry membership alone never qualifies a company.** A company being in US insurance is only discovery-level relevance. High qualification scores require observed evidence of repetitive manual workflows, operational hiring duties, or verified buying-intent signals.

---

## 3. Platform Overview

RamAIn is structured as a multi-tenant (team-isolated) web application:

- **Frontend:** Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, TanStack Query, Recharts, Lucide icons. Served on `http://127.0.0.1:3000`.
- **Backend:** FastAPI (Python), SQLAlchemy 2.x (async), Alembic migrations, Pydantic v2, HTTPX, BeautifulSoup4, Pandas, optional Playwright. Served on `http://127.0.0.1:8000`.
- **Database:** PostgreSQL 15 in local/Docker runtime (SQLite supported for automated tests/fallback via `aiosqlite`). Supabase Auth/RLS migration SQL is included for cloud deployment.
- **Background Worker:** An in-process asyncio worker loop (`app/services/job_worker.py`) polls the `research_jobs` table in the database for queued company research jobs, with retry/backoff, cancellation, and progress tracking.
- **Optional Automation:** n8n Community Edition workflow JSON templates (`n8n/workflows/`) and webhook callbacks.

---

## 4. Complete Navigation Guide

Defined in [app-shell.tsx](file:///Users/prempalhade/.gemini/antigravity/scratch/ramain-growth-engine/frontend/src/components/layout/app-shell.tsx):

| Sidebar Group | Menu Label | Route | Primary Purpose |
|---|---|---|---|
| **Workspace** | Overview | `/` | Real-time KPI summary, conversion rates, attention items, funnel & discovery charts |
| **Companies** | Company Discovery | `/discovery` | Discover, search, and import companies from public sources, Apollo, URLs, or CSV |
| **Companies** | Company Research | `/research` | Run/monitor research jobs, inspect evidence/signals, review job postings |
| **Companies** | Qualified Companies | `/qualified` | Review Account Fit, Research Fit, Completeness, Tiers, and rationale |
| **Sales** | Leads | `/leads` | Manage scored lead records, approve/override scores, inspect score history |
| **Sales** | Contacts | `/contacts` | Manage decision-makers, verification status, Apollo people search, CSV import |
| **Sales** | Outreach | `/outreach` | Generate, edit (versioned), approve, reject, or mock-send outreach drafts |
| **Sales** | Replies | `/replies` | Log inbound replies, inspect deterministic classification & recommended responses |
| **Sales** | Meetings | `/meetings` | Schedule and track discovery meetings, agendas, outcomes, and next steps |
| **Sales** | Sales Pipeline | `/pipeline` | 14-stage CRM Kanban & Table board, deals, tasks, and notes |
| **Insights** | Analytics | `/analytics` | Detailed stage volumes, strict-denominator funnel conversions, outreach breakdown |
| **Insights** | Reports | `/reports` | Executive summaries and CSV-injection-safe report exports |
| **Administration** | Integrations | `/integrations` | Configure/check Apollo, Clay, HubSpot, n8n, PostHog, Email, and Calendar |
| **Administration** | Settings | `/settings` | ICP criteria, scoring weights, team members/roles, notification preferences |

Additional routes outside the sidebar:
- `/companies/[id]` — Full company detail profile (overview, research profile, direct/indirect evidence, signals, job postings, contacts, timeline).
- `/login` — Full-viewport sign-in page.
- `/signup` — Workspace/user registration page.

---

## 5. Detailed Explanation of Every Frontend Page

### 5.1 Overview (`/`)
- **Backend endpoint:** `GET /api/v1/analytics/dashboard` ([analytics.py](file:///Users/prempalhade/.gemini/antigravity/scratch/ramain-growth-engine/backend/app/api/v1/analytics.py)).
- **UI:** [page.tsx](file:///Users/prempalhade/.gemini/antigravity/scratch/ramain-growth-engine/frontend/src/app/page.tsx).
- **Sections:**
  1. **KPI Grid (8 cards):** Companies Discovered, Companies Researched, Qualified Companies, Contacts Identified, Outreach Drafts, Replies Received, Meetings Scheduled, Active Opportunities.
  2. **Pipeline Conversion Summary:** Research to Qualified, Sent to Reply, Reply to Meeting, Meeting to Won (shows `N/A` when denominator is zero).
  3. **Requires Attention:** Links to companies to review, drafts awaiting approval, and logged replies.
  4. **Charts (Recharts):** `Pipeline Funnel` bar chart (stage volumes) and `Discovery Activity` chart (companies discovered and qualified by date).
- **Key Distinction:** All numbers come directly from the active team's PostgreSQL tables. Nothing is hardcoded or fabricated.

### 5.2 Company Discovery (`/discovery`)
- **Backend endpoints:** `POST /discovery/search`, `POST /discovery/import-urls`, `POST /discovery/import-csv`, `POST /companies/bulk-import`, `GET /companies`, `GET /discovery/history`.
- **Discovery Sources Implemented:**
  | Source | Adapter Path | Cost / Auth | What It Provides | Current Status |
  |---|---|---|---|---|
  | **Texas TDI (Socrata)** | `integrations/texas_tdi/adapter.py` | Free public API (no key) | Texas-licensed insurers, categories, addresses | Operational |
  | **Wikidata** | `integrations/wikidata/adapter.py` | Free public SPARQL (no key) | Company identities, official websites, metadata | Operational |
  | **SEC EDGAR** | `integrations/sec_edgar/adapter.py` | Free official API (`User-Agent` header) | US public insurance filers, CIK, SIC codes | Operational |
  | **Apollo** | `integrations/apollo/adapter.py` | Paid/freemium (`APOLLO_API_KEY`) | Company search, org enrichment, people search | Configured & Connected (read-only search; credits capped) |
  | **Manual URL / CSV** | `api/v1/companies.py` | Free | User-supplied websites or CSV spreadsheets | Operational |
- **Deduplication:** Enforced at both service level and database level via unique constraint `(team_id, domain)` on `companies`.
- **Relevance Classification:** Discovery assigns `relevant`, `needs_review`, or `not_relevant` strictly based on US presence and insurance category evidence — not buying intent.

### 5.3 Company Research (`/research` and `/companies/[id]`)
- **Backend endpoints:** `GET /research/overview`, `GET /research/companies`, `POST /research/companies/{company_id}/run`, `POST /research/batch`, `GET /research/jobs`, `POST /research/jobs/{job_id}/cancel`, `POST /research/jobs/{job_id}/retry`, `GET /research/companies/{company_id}/profile`, `GET /evidence`, `POST /evidence/companies/{company_id}`, `GET /signals`, `PATCH /signals/{signal_id}/verify`, `GET /research/export.csv`, `GET/PUT /research/config/weights`.
- **How the Research Engine Works (`services/research.py` + `services/research_intelligence.py`):**
  1. Validates target URLs against SSRF / private IP / metadata ranges (`core/url_safety.py`).
  2. Checks and caches `robots.txt` per domain (when `RESEARCH_RESPECT_ROBOTS_TXT=true`).
  3. Crawls up to `RESEARCH_MAX_PAGES_PER_COMPANY` (default `8`) public pages using `httpx` + `BeautifulSoup4` (2 MB max body, max 3 redirects).
  4. Optional **Playwright** fallback (`RESEARCH_ENABLE_PLAYWRIGHT=false` by default) renders JS-heavy pages only when static HTML is insufficient.
  5. Filters marketing noise and negation phrases (e.g., *"eliminate manual data entry"* is a vendor pitch, not evidence a company performs manual work).
  6. Writes **observed excerpts** strictly into the `evidence` table with exact `source_url`, `content_hash`, `observed_at`, and `evidence_level` (`DIRECT`, `INDIRECT`, or `HYPOTHESIS`).
  7. Writes **interpreted operational problems & RamAIn use-case mappings** into `operational_signals`, linked by `evidence_id`, labeled as `HYPOTHESIS` with `confidence_level` and `missing_information`.
  8. Also supports **Job Postings & Responsibility Extraction** (`/job-postings`, `services/job_postings.py`) for Greenhouse/Lever/Ashby/careers pages or manual entry.
- **Difference Between Fact, Signal, and Hypothesis:**
  - **`DIRECT` Evidence:** The source explicitly establishes a workflow, task, system, or operational condition.
  - **`INDIRECT` Evidence:** A credible signal (e.g., offering claims services or hiring ops roles) that does not directly prove manual effort.
  - **`HYPOTHESIS`:** An inference about a potential repetitive workflow or RamAIn use case. Never presented as a proven customer pain point.
- **Research Fit Score (0–100):** Configured via `ScoringConfig.research_weights`:
  - Operational workflow relevance: `25` pts
  - Strength of supporting evidence: `25` pts
  - Potential RamAIn capability fit: `20` pts
  - Operational complexity & scale: `15` pts
  - Technology or integration friction: `15` pts
  - Tiers: `80–100` Strong fit, `60–79` Potential fit, `40–59` Weak/uncertain fit, `0–39` Insufficient evidence.

### 5.4 Qualified Companies (`/qualified`)
- **Backend endpoints:** `GET /qualification/prospects`, `POST /qualification/companies/{company_id}/evaluate`, `POST /qualification/evaluate-all`, `POST /qualification/companies/{company_id}/override`.
- **Service:** [qualification.py](file:///Users/prempalhade/.gemini/antigravity/scratch/ramain-growth-engine/backend/app/services/qualification.py).
- **Separate Scores Explained:**
  - **Research Fit Score (0–100):** Strength of operational research evidence from `Company.research_score`.
  - **Buying Intent Score (0–100):** Calculated *only* from current, relevant `buying_intent_signals` (`strong=30`, `medium=18`, `weak=8`, multiplied by confidence `high=1.0`, `medium=0.85`, `low=0.6`, capped at 100).
  - **Account Fit Score (0–100):**
    - *If `DIRECT` evidence or non-rejected job responsibilities exist:* `min(45, research_fit//2 + direct_count*8 + min(duty_count,5)*4) + min(25, signals*6) + (15 if target insurance category) + (10 if domain verified) - min(20, contradictory_evidence*8)`.
    - *If NO `DIRECT` evidence exists:* capped at `44` (`min(44, round(research_fit*0.55) + min(indirect_count,4)*5)`).
  - **Research Completeness (0–100%):** Sum of: verified domain (`15`) or non-local domain (`8`), target category (`10`), location (`5`), research completed (`15`), ≥1 evidence (`10`), ≥1 direct evidence (`15`), ≥1 job posting (`15`), ≥1 contact (`8`), ≥1 verified contact (`7`).
- **Tiers:** `tier_1` (Account Fit ≥ 65 & Intent ≥ 40), `tier_2` (Account Fit ≥ 45), `tier_3` (Account Fit ≥ 25), `research_needed` (< 25), `disqualified`.
- **Important:** A qualified company does **not** mean a decision-maker or email address has been verified.

### 5.5 Leads (`/leads`)
- **Backend endpoints:** `GET /leads`, `GET /leads/{lead_id}/score-history`, `POST /leads/{lead_id}/override`, `POST /leads/{lead_id}/approve`, `POST /leads/{lead_id}/recalculate`.
- **Relationship:** One `Lead` record per `(team_id, company_id)` (`uq_team_company_lead`). A company becomes a lead automatically when discovered/scored.
- **Lead Score (0–100, default weights in `ScoringConfig`):**
  - Repetitive manual workflows: `30`
  - Multiple software systems / portals: `20`
  - Relevant operational hiring: `15`
  - Industry relevance: `15`
  - Workflow volume: `10`
  - Relevant decision-maker identified: `10`
  - Default priority thresholds: `high` ≥ 75, `medium` ≥ 50, `low` < 50. Every calculation/override appends an immutable row to `lead_scores`.

### 5.6 Contacts (`/contacts`)
- **Backend endpoints:** `GET /contacts`, `POST /contacts`, `PATCH /contacts/{contact_id}`, `DELETE /contacts/{contact_id}`, `GET /contacts/recommend-titles/{company_id}`, `POST /contacts/import-csv`, `POST /contacts/{contact_id}/score`, `POST /contacts/{contact_id}/status`, `POST /integrations/apollo/people-search`, `POST /integrations/apollo/reveal-contacts`.
- **UI:** Dedicated table with **Add Contact** and **Apollo Search** modals (no fake pre-filled placeholder names).
- **Verification Statuses:** `unverified` (default for manually typed emails — never auto-verified), `source_verified`, `user_verified`, `bounced`.
- **Contact Statuses:** `discovered`, `needs_verification`, `verified`, `outdated`, `rejected`, `do_not_contact`.
- **Suppression:** Contacts/domains added to `suppression_list` are excluded from outreach.

### 5.7 Outreach (`/outreach`)
- **Backend endpoints:** `GET /outreach/drafts`, `POST /outreach/generate`, `PATCH /outreach/drafts/{draft_id}`, `POST /outreach/drafts/{draft_id}/edit-version`, `GET /outreach/drafts/{draft_id}/versions`, `POST /outreach/drafts/{draft_id}/approve`, `POST /outreach/drafts/{draft_id}/reject`, `POST /outreach/drafts/{draft_id}/mark-sent`, `POST /outreach/drafts/{draft_id}/send`, `GET /outreach/email-provider-status`, `GET /outreach/activities`.
- **How Draft Generation Works ([outreach.py](file:///Users/prempalhade/.gemini/antigravity/scratch/ramain-growth-engine/backend/app/services/outreach.py)):**
  - **Default mode (`template_evidence`):** Deterministic Python template grounded in the company's actual `Evidence` excerpts (`source_url` + excerpt) and top `OperationalSignal`. Explicitly states when no direct evidence exists rather than fabricating claims.
  - **Optional LLM mode:** If `OPENAI_API_KEY` is configured in `.env`, calls OpenAI Chat Completions (`OPENAI_MODEL`, default `gpt-4o-mini`) to refine the draft while falling back cleanly to the deterministic template on error.
- **Safety & Distinction:**
  - Mandatory **human approval** before sending.
  - `draft` → `approved` → `sent_manual` or `is_mock_send=true` (simulated) vs actual email send (`EMAIL_PROVIDER=gmail|smtp`).
  - Current environment has `EMAIL_PROVIDER=none`, so **real email sending is disabled**.
  - Version history is stored in `outreach_versions`.

### 5.8 Replies (`/replies`)
- **Backend endpoints:** `GET /replies`, `POST /replies`, `PATCH /replies/{reply_id}/review`.
- **Classifier ([reply_intelligence.py](file:///Users/prempalhade/.gemini/antigravity/scratch/ramain-growth-engine/backend/app/services/reply_intelligence.py)):** Deterministic regex rule engine (NO external AI call) with 13 labels ordered by priority:
  `unsubscribe` (0.96), `out_of_office` (0.94), `negative` (0.92), `wants_meeting` (0.90), `not_interested` (0.90), `requests_pricing` (0.88), `referral` (0.86), `technical_question` (0.85), `not_right_person` (0.85), `follow_up_later` (0.84), `requests_info` (0.84), `interested` (0.82), `unknown` (0.40/0.20).
- **Outputs:** Classification label, confidence float, explanation, `suggested_next_action`, and `suggested_response` (always requires human review).

### 5.9 Meetings (`/meetings`)
- **Backend endpoints:** `GET /meetings`, `POST /meetings`, `PATCH /meetings/{meeting_id}`.
- **Statuses:** `scheduled`, `confirmed`, `completed`, `cancelled`, `rescheduled`, `no_show`.
- **Sources:** `manual`, `google_calendar`, `reply_conversion`.
- **Current Calendar Mode:** `CALENDAR_PROVIDER=manual` (no live Google Calendar OAuth sync active).

### 5.10 Sales Pipeline (`/pipeline`)
- **Backend endpoints:** `GET /pipeline/stages`, `GET /pipeline/board`, `PATCH /pipeline/leads/{lead_id}/stage`, `GET /pipeline/deals`, `POST /pipeline/deals`, `PATCH /pipeline/deals/{deal_id}`, `GET/POST /tasks`, `POST /tasks/{task_id}/complete`, `GET/POST /notes`.
- **14 Default Pipeline Stages (`DEFAULT_PIPELINE_STAGES` in `bootstrap.py`):**
  1. `discovered` — Discovered
  2. `research_pending` — Research Pending
  3. `research_completed` — Research Completed
  4. `qualified` — Qualified
  5. `decision_maker_identified` — Decision-Maker Identified
  6. `outreach_drafted` — Outreach Drafted
  7. `outreach_approved` — Outreach Approved
  8. `contacted` — Contacted
  9. `replied` — Replied
  10. `meeting_scheduled` — Meeting Scheduled
  11. `opportunity` — Opportunity
  12. `won` — Won *(terminal)*
  13. `lost` — Lost *(terminal)*
  14. `disqualified` — Disqualified *(terminal)*
- **Views:** Full-width **Kanban** board (`min-w-[268px] flex-1` per column) and **Table** view. Moving a card calls `PATCH /pipeline/leads/{lead_id}/stage`, updating `leads.pipeline_stage` and logging activity.

### 5.11 Analytics (`/analytics`) & Reports (`/reports`)
- **Backend endpoints:** `GET /analytics/dashboard`, `GET /analytics/funnel`, `GET /analytics/funnel.csv`, `GET /reports/summary`, `GET /reports/export/leads.csv`, `GET /reports/export/companies.csv`, `GET /reports/export/outreach.csv`.
- **Strict-Denominator Funnel:** Zero denominators return `null` (displayed as `N/A`), never misleading `0%` or `>100%`.
- **CSV Injection Safety:** Every CSV export sanitizes cell values via `core/url_safety.py:sanitize_csv_cell` to prevent formula injection (`=`, `+`, `-`, `@`).

### 5.12 Integrations (`/integrations`)
- **Backend endpoints:** `GET /integrations`, `PATCH /integrations/{provider}`, `POST /integrations/{provider}/test`, `GET /integrations/logs`, `POST /integrations/clay/push`, `GET /integrations/clay/export-csv`, `POST /integrations/hubspot/sync`, `POST /webhooks/clay/{team_id}`, `POST /webhooks/n8n/callback`.

### 5.13 Settings (`/settings`)
- **Tabs:**
  1. **Ideal Customer Profile** (`GET/PUT /auth/icp`): target countries, industries, workflows, operational keywords.
  2. **Lead Scoring** (`GET/PUT /auth/scoring-config`): 6 lead-scoring weights + priority thresholds.
  3. **Team & Permissions** (`GET /auth/team/members`, `POST /auth/team/invite`, `PATCH /auth/team/members/{member_id}/role`): team roster and roles.
  4. **Notifications** (`GET/PUT /auth/notifications/prefs`): notification email and toggles.

---

## 6. Complete Metric & Conversion Formulas

From [analytics.py](file:///Users/prempalhade/.gemini/antigravity/scratch/ramain-growth-engine/backend/app/api/v1/analytics.py):

| Metric | Source Calculation | Notes |
|---|---|---|
| Companies Discovered | `count(companies where team_id & not is_deleted)` | Real DB rows |
| Companies Researched | `count(companies where research_status == 'completed')` | Does not guarantee strong evidence |
| Qualified Companies | Leads where `is_human_approved == True` OR `pipeline_stage in {qualified, meeting_scheduled, opportunity, won}` OR (`current_score >= medium_priority_threshold` AND stage in `QUALIFIED_STAGES`) | Prevents inflating count with low-score drafts |
| Contacts Identified | `count(contacts where team_id & not is_deleted)` | Distinct from verified contacts |
| Outreach Drafts | `count(outreach_drafts where team_id)` | All statuses |
| Mock Emails Sent | `count(outreach_drafts where is_mock_send == True)` | Simulated sends only |
| Actually Sent Emails | `count(outreach_drafts where status in {sent, sent_manual, replied} and not is_mock_send)` | Real or manually logged sends |
| Replies Received | Overview: `outreach_drafts.status == 'replied'`; Analytics funnel: `replies` table count | **Known nuance** (see Section 23) |
| Meetings Scheduled | Unique `company_id`s in `meeting_scheduled`/`opportunity`/`won` OR with `meeting_booked` activity | Deduplicated per company |
| Opportunities | Leads in `opportunity` or `won` | Real DB rows |
| Won Deals | Leads in `won` | Real DB rows |

---

## 7. Complete Company Acquisition Workflow (User Manual)

1. **Log In (`/login`):** Sign in with your workspace email and password.
2. **Discover Companies (`/discovery`):** Choose Texas TDI, Wikidata, SEC EDGAR, Apollo (if enabled), or import URLs/CSV. Duplicates by `(team_id, domain)` are automatically skipped.
3. **Run Research (`/research`):** Trigger research on one company or in bulk. The background worker crawls permitted public pages, extracts observed `Evidence`, and generates `HYPOTHESIS` signals. Review job status (`queued` → `running` → `completed` / `failed`).
4. **Evaluate & Qualify (`/qualified`):** Click **Evaluate All Companies** (or **Re-evaluate** per row) to compute Account Fit, Research Fit, Buying Intent, and Completeness. Inspect Tier 1/2/3 vs Research Needed.
5. **Identify Decision-Makers (`/contacts`):** Click **Add Contact** to record a contact manually (defaults to `unverified`) or use **Apollo Search** to find titles matching the company's operational workflow.
6. **Review Leads (`/leads`):** Approve high-priority leads, override scores with mandatory rationale, and view immutable score history.
7. **Draft & Approve Outreach (`/outreach`):** Select a company, generate a grounded draft, edit (creating a version snapshot), and explicitly **Approve**.
8. **Send / Simulate:** Because `EMAIL_PROVIDER=none`, live email delivery is disabled. You can mock-send for workflow testing or mark a draft manually sent after sending outside RamAIn.
9. **Log & Classify Replies (`/replies`):** Paste an inbound reply to run deterministic classification and view recommended next steps. Unsubscribe/negative replies should be added to the suppression list.
10. **Schedule Meetings (`/meetings`):** Manually log scheduled calls, agendas, outcomes, and follow-up dates.
11. **Manage Pipeline (`/pipeline`):** Drag/update leads across the 14 Kanban stages or edit them in Table view.
12. **Track Results (`/analytics` & `/reports`):** Review strict-denominator funnel conversions and download sanitized CSV exports.

---

## 8. Integration Guide & Current Status

| Integration | Adapter | Direction | Credentials Needed | Current Status |
|---|---|---|---|---|
| **Texas TDI (Socrata)** | `integrations/texas_tdi/adapter.py` | Inbound | None (free public API) | Operational |
| **Wikidata** | `integrations/wikidata/adapter.py` | Inbound | None (free SPARQL) | Operational |
| **SEC EDGAR** | `integrations/sec_edgar/adapter.py` | Inbound | None (`SEC_EDGAR_USER_AGENT`) | Operational |
| **Apollo** | `integrations/apollo/adapter.py` | Bidirectional (search/enrich) | `APOLLO_API_KEY` | Configured & Connected (credit cap enforced: default 50/day; reveal/enrichment never runs automatically) |
| **Clay** | `integrations/clay/adapter.py` | Outbound webhook + Inbound callback + CSV | `CLAY_WEBHOOK_URL`, `CLAY_WEBHOOK_SECRET` | Configured (test record required to verify live delivery; 18-column CSV export ready) |
| **HubSpot** | `integrations/hubspot/adapter.py` | Outbound sync | `HUBSPOT_ACCESS_TOKEN`, `HUBSPOT_PORTAL_ID` | Not Configured (optional) |
| **n8n** | `integrations/n8n/adapter.py` | Outbound webhooks + Inbound callbacks | `N8N_WEBHOOK_BASE_URL`, `N8N_WEBHOOK_SECRET` | Not Configured (2 workflow JSON templates ready in `n8n/workflows/`) |
| **PostHog** | `integrations/posthog/adapter.py` | Outbound usage events (no PII) | `POSTHOG_API_KEY` | Not Configured (optional) |
| **Email** | `integrations/email/adapter.py` | Outbound | `EMAIL_PROVIDER=gmail|smtp` + credentials | Disabled (`EMAIL_PROVIDER=none`, mock send allowed) |
| **Calendar** | Manual only | Local DB | `CALENDAR_PROVIDER=google_calendar` | Manual (`CALENDAR_PROVIDER=manual`) |
| **OpenAI (optional)** | `services/outreach.py` | Draft polish | `OPENAI_API_KEY` | Not required (deterministic template fallback active) |

---

## 9. Complete Technology Stack

### Frontend (`frontend/package.json`)
- **Next.js `^15.1.0`** (installed `15.5.31`) — App Router, static/standalone production build.
- **React `^19.0.0` / TypeScript `^5.7.2`** — UI & type safety.
- **Tailwind CSS `^3.4.15`** + `class-variance-authority`, `clsx`, `tailwind-merge` — styling system.
- **TanStack Query `^5.60.5`** — server-state caching and mutations.
- **React Hook Form `^7.53.2` + Zod `^3.23.8`** — form handling and validation.
- **Recharts `^2.13.3`** — bar, line, and funnel charts.
- **Lucide React `^0.460.0`** — icon set.
- **Supabase JS `^2.46.1`** & **PostHog JS `^1.186.0`** — optional client SDKs.
- **Vitest `^2.1.8` + Testing Library** & **Playwright `^1.49.0`** — unit and E2E testing.

### Backend (`backend/requirements.txt`)
- **FastAPI `>=0.115.0` / Uvicorn** — async REST API server.
- **Pydantic `>=2.9.0` / pydantic-settings** — request/response validation and `.env` loading.
- **SQLAlchemy `>=2.0.35` / Alembic `>=1.13.3`** — async ORM and database migrations.
- **asyncpg / psycopg2-binary / aiosqlite** — PostgreSQL (production/local) and SQLite (tests).
- **HTTPX `>=0.27.2`** — async HTTP client for crawling and integrations.
- **BeautifulSoup4 / lxml** — HTML parsing and text extraction.
- **Pandas `>=2.2.3`** — CSV import/export processing.
- **PyJWT / bcrypt** — JWT signing/verification and password hashing.
- **Playwright `>=1.48.0`** — optional headless browser rendering for JS-heavy websites.
- **pytest / pytest-asyncio / respx** — backend automated testing.

---

## 10. Database Architecture & Table Inventory (29 Tables)

All tables inherit `id` (UUID PK), `created_at`, and `updated_at` from `UUIDTimestampMixin`. All tenant-scoped tables carry `team_id` (`FK -> teams.id ON DELETE CASCADE`).

| Module | Table | Purpose | Key Constraints / FKs |
|---|---|---|---|
| **auth.py** | `users` | Login accounts (`email`, `password_hash`, `supabase_uid`, `is_active`) | Unique `email`, `supabase_uid` |
| **auth.py** | `teams` | Multi-tenant workspaces (`name`, `slug`, `notification_prefs`) | Unique `slug` |
| **auth.py** | `team_members` | User-to-team membership + role (`admin`/`growth_lead`/`sdr`/`viewer`) | Unique `(team_id, user_id)` |
| **auth.py** | `icp_profiles` | Target countries, industries, sizes, workflows, titles, keywords | FK `team_id` |
| **auth.py** | `scoring_configs` | 6 lead weights, thresholds, 5 `research_weights` | Unique `team_id` |
| **company.py** | `companies` | Core company record, discovery, research profile, qualification | Unique `(team_id, domain)` |
| **company.py** | `company_sources` | Provenance URLs (`website`, `careers`, `apollo`, `clay`, `csv`, `manual`) | FK `company_id` |
| **company.py** | `research_jobs` | Durable background crawl queue (`queued`/`running`/`completed`/`failed`/`cancelled`) | FK `company_id`, `triggered_by` |
| **company.py** | `evidence` | Observed public excerpts (`DIRECT`/`INDIRECT`/`HYPOTHESIS`, `content_hash`) | FK `company_id`, `research_job_id` |
| **company.py** | `operational_signals` | Interpreted problems & RamAIn use cases linked to evidence | FK `company_id`, `evidence_id` |
| **crm.py** | `contacts` | Decision-makers, verification status, suppression, Apollo/HubSpot IDs | FK `company_id` |
| **crm.py** | `leads` | Company sales record, stage, score, priority, approval | Unique `(team_id, company_id)` |
| **crm.py** | `lead_scores` | Append-only score & override audit history | FK `lead_id`, `scored_by` |
| **crm.py** | `pipeline_stages` | Configurable 14-stage CRM definition | Unique `(team_id, key)` |
| **crm.py** | `deals` | Opportunities (`value_usd`, `status`, `probability`, `loss_reason`) | FK `lead_id`, `company_id` |
| **crm.py** | `tasks` | Follow-up tasks tied to leads/companies | FK `lead_id`, `company_id`, `assigned_to` |
| **crm.py** | `notes` | Free-text operator notes | FK `lead_id`, `company_id`, `author_user_id` |
| **gtm.py** | `job_postings` | Ingested ATS/careers/manual job descriptions | Unique `(team_id, company_id, content_hash)` |
| **gtm.py** | `job_responsibilities` | Quoted duty passages linked to workflow categories | FK `job_posting_id`, `evidence_id` |
| **gtm.py** | `buying_intent_signals` | Current/relevant intent triggers with strength & confidence | Unique `(team_id, company_id, content_hash)` |
| **gtm.py** | `outreach_versions` | Immutable edit history snapshots for drafts | FK `draft_id`, `edited_by` |
| **gtm.py** | `replies` | Inbound replies with classification & suggested responses | FK `company_id`, `contact_id`, `draft_id` |
| **gtm.py** | `meetings` | Scheduled/completed meetings, agenda, outcomes | FK `company_id`, `lead_id`, `contact_id` |
| **gtm.py** | `suppression_list` | Do-not-contact emails/domains | FK `team_id`, `contact_id` |
| **outreach.py** | `outreach_campaigns` | Optional outreach campaign groupings | FK `team_id` |
| **outreach.py** | `outreach_drafts` | Generated emails, LinkedIn intros, follow-ups, approval & send flags | FK `company_id`, `lead_id`, `contact_id` |
| **outreach.py** | `outreach_activities` | Audit log of draft/send/reply/meeting/stage events | FK `company_id`, `lead_id`, `draft_id` |
| **system.py** | `integrations` | Per-team provider status, credit caps, non-secret config | Unique `(team_id, provider)` |
| **system.py** | `integration_sync_logs` | Sync execution logs, errors, credits consumed | FK `team_id` |
| **system.py** | `workflow_runs` | n8n webhook dispatch logs | FK `team_id` |
| **system.py** | `notifications` | In-app notification bell items | FK `team_id`, `user_id` |
| **system.py** | `audit_logs` | Security and operator action audit trail | FK `team_id`, `actor_user_id` |

*(Count note: 32 SQLAlchemy model classes across 6 files: 5 auth + 5 company + 7 crm + 7 gtm + 3 outreach + 5 system = **32 tables**.)*

### Entity Relationship Diagram

```mermaid
erDiagram
    TEAMS ||--o{ TEAM_MEMBERS : has
    USERS ||--o{ TEAM_MEMBERS : joins
    TEAMS ||--o{ COMPANIES : owns
    COMPANIES ||--o{ COMPANY_SOURCES : provenance
    COMPANIES ||--o{ RESEARCH_JOBS : runs
    COMPANIES ||--o{ EVIDENCE : collects
    EVIDENCE ||--o{ OPERATIONAL_SIGNALS : supports
    COMPANIES ||--o{ JOB_POSTINGS : hires
    JOB_POSTINGS ||--o{ JOB_RESPONSIBILITIES : extracts
    COMPANIES ||--o{ BUYING_INTENT_SIGNALS : triggers
    COMPANIES ||--o{ CONTACTS : employs
    COMPANIES ||--|| LEADS : qualifies_as
    LEADS ||--o{ LEAD_SCORES : tracks
    LEADS ||--o{ DEALS : converts_to
    COMPANIES ||--o{ OUTREACH_DRAFTS : targets
    OUTREACH_DRAFTS ||--o{ OUTREACH_VERSIONS : versions
    OUTREACH_DRAFTS ||--o{ REPLIES : receives
    COMPANIES ||--o{ MEETINGS : schedules
```

---

## 11. Complete Technical Architecture Diagrams

### High-Level Architecture

```mermaid
flowchart LR
    U[User Browser] -->|HTTP :3000| FE["Next.js 15 Frontend"]
    FE -->|REST JSON + JWT :8000| BE["FastAPI Backend"]
    BE --> SVC["Services (Discovery, Research, Scoring, Outreach, Replies)"]
    SVC --> DB[("PostgreSQL 15")]
    BG["Async Research Worker Loop"] --> DB
    BG -->|HTTPX / robots.txt / optional Playwright| WEB["Public Company Websites"]
    SVC --> EXT["Optional APIs (Texas TDI, Wikidata, SEC EDGAR, Apollo, Clay, HubSpot, n8n, PostHog)"]
```

### Customer Acquisition Lifecycle

```mermaid
flowchart LR
    D[Discovery] --> R[Research Jobs]
    R --> E[Evidence & Signals]
    E --> Q[Qualification]
    Q --> C[Contacts]
    C --> L[Leads]
    L --> O[Outreach Draft & Approval]
    O --> S[Mock / Manual Send]
    S --> RP[Replies]
    RP --> M[Meetings]
    M --> OP[Opportunity / Deal]
    OP --> W[Won / Lost]
```

---

## 12. Security, Privacy & Data Management

- **Authentication:** JWT signed with `SECRET_KEY` (production startup rejects weak/default secrets under 32 chars in `config.py:validate_production_secrets()`). Passwords hashed with `bcrypt`. Supports optional Supabase token exchange (`POST /api/v1/auth/supabase/exchange`).
- **Multi-Tenant Isolation:** Every backend query filters by `ctx.team.id` derived from the verified JWT. Supabase SQL migration (`supabase/migrations/202612190001_initial_rls_and_fts.sql`) provides Row Level Security policies for cloud Postgres.
- **Rate Limiting:** Global API rate-limit dependency applied to `/api/v1` (`core/rate_limit.py`).
- **SSRF Protection:** Every crawled URL and redirect hop is validated against private/loopback/metadata IP ranges (`core/url_safety.py:validate_public_http_url`).
- **Crawler Ethics:** Caches and respects `robots.txt` per domain, caps response bodies at `2 MB`, max `3` redirects, never bypasses CAPTCHAs or logins, never scrapes LinkedIn.
- **Webhook Security:** Clay inbound webhook (`/webhooks/clay/{team_id}`) fails closed if `CLAY_WEBHOOK_SECRET` is unset and verifies signatures when set.
- **CSV Injection Protection:** All exported CSV cells are sanitized against formula execution.
- **Secrets Handling:** Loaded strictly from environment variables / `.env`; never exposed to frontend bundles.

---

## 13. Current Implementation Status

| Feature Area | Status | Verification Evidence |
|---|---|---|
| Full-width UI & 14 sidebar tabs | **PASS** | Visually inspected at `1920×1080` (`main=1664px`, `overflow=False`) and `1280×800` (`LAPTOP_1280_OVERFLOW: []`, `0` console/page/HTTP errors) |
| Frontend Unit Tests (Vitest) | **PASS** | `4/4` passed (`src/test/components.test.tsx`) |
| Frontend Production Build | **PASS** | `next build` compiled `19/19` routes; `tsc --noEmit` `0` errors |
| Backend Automated Suite (`pytest`) | **PASS** | `37/37` passed (prior to frontend-only CSS edits) |
| Company Discovery (Public + Manual) | **PASS (code + prior runs)** | Texas TDI, Wikidata, SEC EDGAR, URL, CSV implemented & tested |
| Deep Research & Evidence Separation | **PASS (automated tests)** | `test_step2_research.py` + `DIRECT`/`INDIRECT`/`HYPOTHESIS` schema verified |
| Dual Qualification & Scoring | **PASS (automated tests)** | `qualification.py` + `scoring.py` + `test_security_and_scoring.py` |
| Contacts & Manual Verification | **PASS (fixed & tested)** | Unverified default; no placeholder fake names; modal creation |
| Outreach Drafts & Human Approval | **PASS (automated tests)** | Template fallback works without OpenAI; version history implemented |
| Live Email Sending | **DISABLED / NOT CONFIGURED** | `EMAIL_PROVIDER=none`; only mock/manual sending available |
| Reply Classification | **PASS (code verified)** | Deterministic regex engine (`reply_intelligence.py`, 13 classes) |
| Calendar Sync | **NOT CONFIGURED (Manual)** | `CALENDAR_PROVIDER=manual` |
| Apollo Integration | **CONNECTED (Restricted)** | Key configured; read-only search available; credits capped (`50/day`) |
| Clay Integration | **CONFIGURED (Unverified Live)** | Webhook configured; test record needed to verify delivery; 18-col CSV export works |
| HubSpot / n8n / PostHog | **NOT CONFIGURED** | Adapters & n8n workflow JSONs implemented; awaiting credentials |
| Mutating Playwright E2E Spec | **NOT RUN LIVE** | `frontend/e2e/growth-engine.spec.ts` kept unrun on live DB to preserve data |

---

## 14. Known Bugs, Nuances & Current Limitations

1. **Overview vs Analytics Reply Rate:** Overview (`/analytics/dashboard`) counts `OutreachDraft.status == 'replied'` (`0` → `N/A`), whereas Analytics (`/analytics/funnel`) counts rows in the `replies` table (`1/1` → `100%`).
2. **Discovery Activity Chart (1-day data):** Displays single data dots when the workspace DB only contains companies discovered on one date.
3. **Clay `last_error` Diagnostic String:** An existing row in `integrations.last_error` retains older diagnostic text inside the collapsed expander until **Check Status** is clicked.
4. **Live Email & Calendar Disabled:** Sending real emails and syncing Google Calendar require external OAuth/SMTP configuration not currently enabled.
5. **Unverified Live Integrations:** Clay outbound webhook, HubSpot sync, n8n workflows, and PostHog event delivery have not been verified against live external accounts.
6. **In-Process Research Worker:** The worker loop runs inside the FastAPI process (`asyncio.create_task`). For multi-replica production scaling, move it to a dedicated worker container/service.

---

## 15. Complete Glossary

- **Account Fit Score (0–100):** Measures how well a company fits RamAIn based on *actual observed operational evidence*, industry category, and domain verification. Capped at `44` when no `DIRECT` evidence exists.
- **API / REST API:** Application Programming Interface — the structured HTTP JSON endpoints under `/api/v1` that connect the Next.js frontend to the FastAPI backend.
- **Buying Intent Score (0–100):** Measures active timing signals (`buying_intent_signals`), completely separate from Research Fit.
- **Company Discovery:** Finding candidate companies via Texas TDI, Wikidata, SEC EDGAR, Apollo, URLs, or CSV imports.
- **Company Research:** Automated permitted crawling of a company's public pages and job postings to gather evidence of repetitive workflows.
- **Deduplication:** Preventing duplicate companies via `(team_id, domain)` unique constraint and duplicate job/intent signals via `content_hash`.
- **Direct Evidence (`DIRECT`):** Public text that explicitly describes a workflow, task, system, or operational condition.
- **Hypothesis (`HYPOTHESIS`):** An AI/heuristic inference about a possible operational pain point or RamAIn use case — **never** a verified fact.
- **Indirect Evidence (`INDIRECT`):** A credible operational signal that does not directly prove manual repetitive work.
- **Lead:** A `Company` record tracked inside the CRM sales pipeline (`leads` table), with a score, priority, owner, and stage.
- **Mock Email:** A simulated email send (`is_mock_send=true`) for safely testing the outreach workflow without contacting anyone.
- **ORM (SQLAlchemy):** Object-Relational Mapper translating Python classes into PostgreSQL tables and queries.
- **RLS (Row Level Security):** PostgreSQL database-level rule ensuring users can only read/write rows belonging to their own team.
- **Research Completeness (0–100%):** Measures how much identity, research, job posting, and contact data has been gathered for a company.
- **Research Fit Score (0–100):** Evaluates workflow relevance, evidence strength, capability fit, complexity/scale, and tech friction (`25+25+20+15+15`).
- **SSRF (Server-Side Request Forgery):** A security attack where a server is tricked into fetching internal/private IP addresses; blocked by `validate_public_http_url`.
- **Suppression List:** Emails and domains marked do-not-contact to prevent future outreach.
- **Webhook:** An HTTP callback sent automatically when an event occurs (e.g., Clay enrichment callback or n8n lifecycle event).

---

## 16. Safe Manual Functional Testing Checklist

*(All tests below are safe to run locally without sending real emails, consuming Apollo credits, pushing live records to Clay, or deleting existing data.)*

| # | Area | Action | Expected Result | Safe? |
|---|---|---|---|---|
| 1 | Login | Open `http://127.0.0.1:3000/login` and sign in | Redirects to `/` Overview with live DB KPIs | Yes |
| 2 | Overview | Verify KPI cards, conversion rates, and charts load | No `undefined`/`NaN`, `N/A` shown on zero denominators | Yes |
| 3 | Discovery | Filter saved companies and open a company row | Table filters cleanly; opens `/companies/[id]` | Yes |
| 4 | Research | Open `/research` and inspect completed job & evidence | `DIRECT`/`INDIRECT`/`HYPOTHESIS` clearly separated with source URLs | Yes |
| 5 | Qualified | Filter by Tier 1/2/3/Research Needed on `/qualified` | Counts match table rows; buttons stay single-line | Yes |
| 6 | Contacts | Click **Add Contact** modal with a test email | Saves as `unverified` (never auto-verified) | Yes (delete test row afterward if desired) |
| 7 | Outreach | Inspect existing draft versions & approval status | Clearly distinguishes draft / approved / mock send / sent | Yes |
| 8 | Replies | Review existing logged replies on `/replies` | Shows classification, confidence, explanation, next action | Yes |
| 9 | Pipeline | Switch between Kanban and Table views on `/pipeline` | All 14 stages visible, full viewport width, no clipped cards | Yes |
| 10 | Analytics | Compare `/analytics` Funnel table & Stage chart | Strict subset denominators, `N/A` on zero | Yes |
| 11 | Reports | Download CSV exports on `/reports` and Clay CSV on `/integrations` | Valid CSV opens cleanly without formula injection | Yes |
| 12 | Integrations | Click **Check Status** on Clay (do **not** push records) | Refreshes status to `configured` without pushing live data | Yes |
| 13 | Settings | Switch across all 4 tabs (`ICP`, `Lead Scoring`, `Team`, `Notifications`) | Forms span cleanly across full width | Yes |

---

## 17. Infrastructure & Local Startup Reference

Configured in [docker-compose.yml](file:///Users/prempalhade/.gemini/antigravity/scratch/ramain-growth-engine/docker-compose.yml):
- **PostgreSQL 15** — port `5432`, healthcheck `pg_isready -U ramain -d ramain_growth`.
- **FastAPI Backend** — port `8000`, healthcheck `GET /health`.
- **Next.js Frontend** — port `3000`, standalone production server (`node .next/standalone/server.js` after copying `.next/static` to `.next/standalone/.next/static`).
- **n8n (optional)** — port `5678`, workflows located in `n8n/workflows/ramain_daily_followups.json` and `n8n/workflows/ramain_gtm_lifecycle_router.json`.

---

*End of Documentation — Generated directly from source code inspection without modifying application code, database records, or external services.*
