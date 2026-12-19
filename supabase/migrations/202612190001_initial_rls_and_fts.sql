-- ==============================================================================
-- RamAIn Growth Engine — Supabase PostgreSQL Extensions, FTS Indexes, and RLS
-- Run after Alembic initial schema migration in Supabase SQL Editor or CLI.
-- ==============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Helper function: checks if the current Supabase authenticated user belongs to team_id
CREATE OR REPLACE FUNCTION public.is_team_member(target_team_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
  SELECT EXISTS (
    SELECT 1
    FROM public.team_members tm
    JOIN public.users u ON u.id = tm.user_id
    WHERE tm.team_id = target_team_id
      AND (u.supabase_uid = auth.uid()::text OR u.id = auth.uid())
  );
$$;

-- Full-text search indexes for fast company and evidence discovery
CREATE INDEX IF NOT EXISTS idx_companies_fts
  ON public.companies
  USING GIN (to_tsvector('english', coalesce(name, '') || ' ' || coalesce(industry, '') || ' ' || coalesce(description, '')));

CREATE INDEX IF NOT EXISTS idx_evidence_fts
  ON public.evidence
  USING GIN (to_tsvector('english', coalesce(observed_fact, '') || ' ' || coalesce(excerpt, '')));

-- Enable Row Level Security on all tables including public.users
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.teams ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.team_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.icp_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scoring_configs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.companies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.company_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.research_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.operational_signals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.contacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.leads ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.lead_scores ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pipeline_stages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.deals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.outreach_campaigns ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.outreach_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.outreach_activities ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.integrations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.integration_sync_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workflow_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;

-- Policies: Users can read/write rows only for teams they belong to
DO $$
DECLARE
  tbl text;
BEGIN
  FOREACH tbl IN ARRAY ARRAY[
    'icp_profiles', 'scoring_configs', 'companies', 'company_sources',
    'research_jobs', 'evidence', 'operational_signals', 'contacts',
    'leads', 'lead_scores', 'pipeline_stages', 'deals', 'tasks', 'notes',
    'outreach_campaigns', 'outreach_drafts', 'outreach_activities',
    'integrations', 'integration_sync_logs', 'workflow_runs', 'notifications',
    'audit_logs'
  ]
  LOOP
    EXECUTE format('DROP POLICY IF EXISTS team_isolation_policy ON public.%I', tbl);
    EXECUTE format(
      'CREATE POLICY team_isolation_policy ON public.%I FOR ALL USING (public.is_team_member(team_id)) WITH CHECK (public.is_team_member(team_id))',
      tbl
    );
  END LOOP;
END $$;

DROP POLICY IF EXISTS users_self_select_policy ON public.users;
CREATE POLICY users_self_select_policy ON public.users
  FOR SELECT USING (supabase_uid = auth.uid()::text OR id = auth.uid());

DROP POLICY IF EXISTS teams_select_policy ON public.teams;
CREATE POLICY teams_select_policy ON public.teams
  FOR SELECT USING (public.is_team_member(id));

DROP POLICY IF EXISTS team_members_select_policy ON public.team_members;
CREATE POLICY team_members_select_policy ON public.team_members
  FOR SELECT USING (public.is_team_member(team_id));
