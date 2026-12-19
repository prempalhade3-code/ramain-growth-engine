# Deployment & Cost Alternatives

RamAIn Growth Engine is designed for zero initial software budget during validation while remaining ready for production scaling.

## Option A: Recommended Low-Cost Cloud Stack

| Component | Provider | Notes & Cost Considerations |
| :--- | :--- | :--- |
| Frontend (Next.js) | **Vercel** | Hobby tier is free for non-commercial/personal evaluation; commercial startup teams should budget for Vercel Pro (\$20/user/month) per Vercel's terms. |
| Database & Auth | **Supabase** | Free tier includes 500 MB PostgreSQL, Supabase Auth (50,000 MAU), and Row Level Security. Free projects pause after 7 days of inactivity; Pro is \$25/month for production uptime. |
| Backend (FastAPI) | **Render / Railway / Fly.io** | Render free web services spin down on idle; production always-on Python containers typically cost \$5–\$7/month (Railway Hobby / Render Starter / Fly.io). |
| Automation (n8n) | **Self-hosted Docker** | n8n Community Edition is free to self-host on a \$4–\$6/month VPS (Hetzner/DigitalOcean) alongside or separate from the backend. |
| Analytics | **PostHog** | Free tier includes 1M events/month (no PII sent from RamAIn). |

## Option B: Single-VPS Self-Hosted Docker Compose

Run `postgres`, `backend`, `frontend`, and `n8n` on a single 2 vCPU / 4 GB RAM Linux VPS (\$6–\$12/month) behind Caddy or Nginx with automatic TLS:

```bash
cp .env.example .env
# Edit .env with strong SECRET_KEY and production origins
docker compose up -d --build
```

## Database Migrations & Supabase RLS Setup

1. Run Alembic migrations against PostgreSQL:
   ```bash
   cd backend
   DATABASE_SYNC_URL="postgresql+psycopg2://postgres:PASSWORD@db.PROJECT.supabase.co:5432/postgres" alembic upgrade head
   ```
2. Apply Supabase Row Level Security and full-text search indexes by running `supabase/migrations/202612190001_initial_rls_and_fts.sql` in the Supabase SQL Editor.

## Backup & Recovery

- **Supabase**: Enable daily automated backups (or run `pg_dump` via cron on Free tier).
- **Self-hosted Postgres**: Schedule daily `pg_dump -Fc ramain_growth > backup_$(date +%F).dump` to encrypted object storage.
