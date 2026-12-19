# ramain

b2b customer discovery, company research, prospect qualification, and crm pipeline platform for ramain.

### tldr

ramain helps a growth team discover target companies, research their public operations, collect traceable evidence, score account fit, manage decision-makers, draft outreach for human approval, track replies and meetings, and run a 14-stage sales pipeline from one workspace.

### what it does

1. enter or discover a company from public directories (texas tdi, wikidata, sec edgar), apollo search, urls, or csv imports.
2. run background research to verify the official website, crawl permitted public pages, and query configured external sources.
3. extract observed facts (`DIRECT` / `INDIRECT`) separately from inferred automation hypotheses (`HYPOTHESIS`).
4. evaluate account fit, research fit, buying intent, and data completeness independently from contact verification.
5. manage contacts, generate evidence-grounded outreach drafts with version history, require human approval before sending, log and classify replies, and schedule meetings.
6. track opportunities across a 14-stage kanban and table pipeline with csv-injection-safe exports.

discovery and research status honesty:
- operational without extra keys: texas tdi, wikidata (multi-variant resolver), sec edgar, manual url/csv import, static website crawling (`httpx` + `beautifulsoup4`), deterministic evidence extraction, scoring, outreach template generation, reply classification, and crm pipeline.
- optional / requires credentials: apollo search and enrichment (`APOLLO_API_KEY`), clay webhook (`CLAY_WEBHOOK_URL` + `CLAY_WEBHOOK_SECRET`), live web search (`BRAVE_SEARCH_API_KEY` or `GOOGLE_CSE_API_KEY` + `GOOGLE_CSE_CX`), hubspot, n8n, posthog, openai draft polish, live email (`EMAIL_PROVIDER`), and google calendar.

### core capabilities

- multi-source company discovery with domain deduplication and relevance classification.
- ssrf-safe and `robots.txt`-aware web crawler with optional playwright fallback for js-heavy pages.
- multi-source discovery layer with url canonicalization, industry-aware query generation, independent-domain coverage, and cross-source verification (`DIRECT`, `CORROBORATED`, `CONFLICTED`, `INDIRECT`, `UNVERIFIED`).
- separate scoring models for research fit (0-100), account fit (0-100), buying intent (0-100), and lead priority with append-only score history.
- human-in-the-loop outreach drafts, reply classification (13 deterministic classes), suppression list, and meeting tracking.
- full-width responsive crm ui with 14 pipeline stages, analytics funnel, and sanitized csv exports.

### tech stack

- frontend: next.js 15 (app router), react 19, typescript, tailwind css, tanstack query, react hook form, zod, recharts, lucide-react
- backend: python, fastapi, pydantic v2, sqlalchemy 2.x (async), alembic, httpx, beautifulsoup4, lxml, pandas, pyjwt, bcrypt
- database and infrastructure: postgresql 15 (sqlite supported for local tests), supabase auth/rls migration sql, docker, docker compose
- research and data extraction: httpx, beautifulsoup4, optional playwright, wikidata api, sec edgar api, texas tdi socrata api, pluggable brave search and google cse adapters
- integrations: apollo, clay, hubspot, n8n, posthog, optional openai, optional smtp/gmail
- testing and development: pytest, pytest-asyncio, respx, vitest, testing library, playwright e2e

### architecture

```mermaid
flowchart LR
  u[browser] --> fe[next.js 15 frontend]
  fe -->|rest json + jwt| be[fastapi backend]
  be --> svc[discovery, research, scoring, outreach, replies]
  svc --> db[(postgresql 15)]
  w[async research worker] --> db
  w -->|httpx / robots.txt / optional playwright| web[public websites]
  svc --> ext[wikidata, sec edgar, texas tdi, optional apis]
```

### project structure

```text
backend/
  alembic/               database migrations
  app/api/v1/            fastapi route modules
  app/core/              config, auth deps, security, rate limit, url safety
  app/integrations/      apollo, clay, email, hubspot, n8n, posthog, sec_edgar, texas_tdi, web_search, wikidata
  app/models/            sqlalchemy orm models (32 tables)
  app/schemas/           pydantic request/response schemas
  app/services/          discovery, research, multi-source verification, qualification, scoring, outreach, replies
  tests/                 pytest automated test suite
frontend/
  src/app/               next.js app router pages (14 workspace tabs + company detail + auth)
  src/components/        app shell and reusable ui components
  src/lib/               api client, auth context, types, helpers
  src/test/              vitest unit tests
  e2e/                   playwright e2e spec
docs/                    architecture, schema, deployment, and platform documentation
n8n/                     example workflow json definitions
supabase/                postgresql rls and full-text search migration sql
```

### getting started

prerequisites: python 3.11+, node.js 20+, postgresql 15 (or docker compose).

1. clone and configure environment:

```bash
git clone https://github.com/prempalhade3-code/ramain-growth-engine.git
cd ramain-growth-engine
cp .env.example .env
```

2. start postgresql (or full stack) with docker compose:

```bash
docker compose up -d postgres
```

3. install and run the backend:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

4. install and run the frontend:

```bash
cd frontend
npm install
npm run dev
```

open `http://127.0.0.1:3000`.

### environment variables

see `.env.example` for the full list. common variables:

- `DATABASE_URL` / `DATABASE_SYNC_URL`: postgresql connection strings
- `SECRET_KEY`: jwt signing secret (minimum 32 chars in production)
- `ALLOWED_ORIGINS`: comma-separated cors origins
- `NEXT_PUBLIC_API_URL`: backend api base url for the frontend
- `SEC_EDGAR_USER_AGENT`: descriptive user-agent required by sec fair access policy
- `APOLLO_API_KEY` / `APOLLO_DAILY_CREDIT_LIMIT`: optional apollo integration and credit cap
- `CLAY_WEBHOOK_URL` / `CLAY_WEBHOOK_SECRET`: optional clay webhook integration
- `BRAVE_SEARCH_API_KEY` or `GOOGLE_CSE_API_KEY` + `GOOGLE_CSE_CX`: optional live open-web search providers
- `EMAIL_PROVIDER`: `none` (default), `mock`, `gmail`, or `smtp`
- `CALENDAR_PROVIDER`: `manual` (default) or `google_calendar`
- `RESEARCH_ENABLE_PLAYWRIGHT`: `false` by default

never commit `.env` files or real credentials.

### current limitations

- live open-web search for news, third-party job boards, and industry publications requires configuring `BRAVE_SEARCH_API_KEY` or `GOOGLE_CSE_API_KEY` + `GOOGLE_CSE_CX`.
- regional insurance entities absent from wikidata require either manual domain entry or an external search/enrichment key before deep crawling.
- live email sending is disabled by default (`EMAIL_PROVIDER=none`) and calendar sync is manual (`CALENDAR_PROVIDER=manual`).
- hubspot, n8n, and posthog adapters are implemented but require external credentials for live verification.
- the background research worker runs inside the fastapi process via asyncio.

### development

run backend tests:

```bash
cd backend && .venv/bin/pytest -q
```

run frontend tests and production build:

```bash
cd frontend && npm test && npx tsc --noEmit && npm run build
```

### license

no license has been selected yet.
