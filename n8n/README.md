# n8n Community Edition Automation Setup

RamAIn Growth Engine emits authenticated webhooks (`X-RamAIn-Signature` HMAC-SHA256) for all 10 GTM lifecycle events:

1. `company_imported`
2. `company_research_completed`
3. `prospect_qualified`
4. `decision_maker_identified`
5. `lead_approved`
6. `outreach_draft_generated`
7. `outreach_sent_manual`
8. `reply_received`
9. `follow_up_due`
10. `meeting_booked`

## Importing Workflows

1. Start n8n locally via Docker Compose (`docker compose up n8n`) or self-hosted n8n Community Edition.
2. Open n8n UI at `http://localhost:5678`.
3. Import `workflows/ramain_gtm_lifecycle_router.json` and `workflows/ramain_daily_followups.json`.
4. Set `N8N_WEBHOOK_BASE_URL=http://localhost:5678/webhook` (or `http://n8n:5678/webhook` inside Docker) and `N8N_WEBHOOK_SECRET` in `.env`.
5. Test the connection from the **Integrations** page inside RamAIn Growth Engine.
