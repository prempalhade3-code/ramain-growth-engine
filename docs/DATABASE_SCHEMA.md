# Database Schema & Relationships

All tables use `UUID` primary keys, `created_at` / `updated_at` timestamps, and `team_id` foreign keys for tenant isolation and Supabase Row Level Security (`supabase/migrations/202612190001_initial_rls_and_fts.sql`).

## Entity Groups

1. **Identity & Configuration**
   - `users`: Registered user accounts (`email`, `password_hash`, `supabase_uid`).
   - `teams`: Growth team workspaces + notification preferences.
   - `team_members`: Joins `users` and `teams` with RBAC `role` (`admin`, `growth_lead`, `sdr`, `viewer`).
   - `icp_profiles`: Target countries, industries, company sizes, workflows, titles, and keywords.
   - `scoring_configs`: Configurable scoring point weights (default 30/20/15/15/10/10) and High/Medium thresholds.

2. **Discovery & Problem Intelligence**
   - `companies`: Unique per `(team_id, domain)` to prevent duplicate company entries.
   - `company_sources`: Provenance links (`website`, `careers`, `apollo`, `clay`, `csv`, `manual`).
   - `research_jobs`: Background/sync crawl status, `pages_crawled`, `evidence_found`, `signals_found`, `missing_information`, `error_message`.
   - `evidence`: Strictly observed public facts (`source_url`, `page_type`, `observed_fact`, `excerpt`, `content_hash`, `observed_at`).
   - `operational_signals`: Interpreted workflow problem hypotheses & RamAIn use-case mappings linked via `evidence_id`, with `confidence_level`, `analysis_method`, and `missing_information`.

3. **Qualification, Decision-Makers & CRM Pipeline**
   - `leads`: 1:1 prospect record per `(team_id, company_id)` holding `pipeline_stage`, `current_score`, `priority`, `score_breakdown`, `missing_evidence`, `is_human_approved`, `is_manual_override`.
   - `lead_scores`: Append-only historical score audit table (preserves every automated calculation and human override).
   - `contacts`: Decision-makers linked to `company_id`, tracking `data_source`, `verification_status`, `relevance`, and `associated_workflow`.
   - `pipeline_stages`: 14 ordered stages from `discovered` to `won`/`lost`/`disqualified`.
   - `deals`: Commercial opportunity records with `value_usd` and `hubspot_deal_id`.
   - `tasks`: Follow-up reminders and action items.
   - `notes`: Qualitative team notes on leads/companies.

4. **Outreach & Integrations**
   - `outreach_campaigns`, `outreach_drafts`, `outreach_activities`: Draft generation grounded in `evidence_used`, manual approval timestamps, manual send tracking, and reply outcomes.
   - `integrations`, `integration_sync_logs`: Provider status, daily credit caps/usage, sync errors.
   - `workflow_runs`, `notifications`, `audit_logs`: n8n webhook execution history, team alerts, and security audit trail.
