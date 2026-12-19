export interface User {
  id: string;
  email: string;
  full_name: string;
  job_title?: string | null;
  is_active: boolean;
  role: "admin" | "growth_lead" | "sdr" | "viewer";
  team_id: string;
  team_name: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface Company {
  id: string;
  name: string;
  website: string;
  domain: string;
  industry: string;
  sub_industry?: string | null;
  insurance_category?: string | null;
  business_type?: string | null;
  us_presence?: "verified_us" | "non_us" | "unknown";
  relevance_classification?: "relevant" | "needs_review" | "not_relevant";
  relevance_reason?: string | null;
  discovery_source_url?: string | null;
  discovery_evidence?: string | null;
  scale_indicator?: string | null;
  external_id?: string | null;
  is_incomplete?: boolean;
  missing_fields?: string[];
  country: string;
  location?: string | null;
  description?: string | null;
  employee_count?: number | null;
  size_band?: string | null;
  discovery_source: string;
  research_status: string;
  research_score?: number | null;
  research_fit_tier?: string | null;
  research_confidence?: string | null;
  research_score_breakdown?: Record<string, { points?: number; max?: number; reason?: string; evidence_ids?: string[] }>;
  research_conclusion?: string | null;
  research_profile_json?: Record<string, unknown>;
  research_score_override?: boolean;
  research_score_override_reason?: string | null;
  qualification_status: string;
  apollo_org_id?: string | null;
  hubspot_company_id?: string | null;
  clay_enriched_at?: string | null;
  last_researched_at?: string | null;
  discovered_at: string;
  lead_id?: string | null;
  lead_score?: number | null;
  priority?: "high" | "medium" | "low" | "unqualified" | null;
  pipeline_stage?: string | null;
}

export interface Evidence {
  id: string;
  company_id: string;
  source_url: string;
  evidence_title?: string | null;
  source_type?: string;
  publisher?: string | null;
  published_at?: string | null;
  page_title?: string | null;
  page_type: string;
  finding_category?: string;
  confidence_level?: string;
  evidence_level?: "DIRECT" | "INDIRECT" | "HYPOTHESIS";
  workflow_name?: string | null;
  research_notes?: string | null;
  is_contradictory?: boolean;
  observed_fact: string;
  excerpt: string;
  extraction_method: string;
  verification_status?: string;
  observed_at: string;
}

export interface OperationalSignal {
  id: string;
  company_id: string;
  evidence_id?: string | null;
  signal_category: string;
  workflow_name?: string | null;
  process_summary?: string | null;
  departments_roles?: string | null;
  employee_tasks?: string | null;
  systems_involved?: string | null;
  manual_indicators?: string | null;
  expected_benefit?: string | null;
  feasibility?: string;
  evidence_level?: string;
  possible_problem: string;
  ramain_use_case: string;
  confidence_level: "low" | "medium" | "high";
  confidence_score: number;
  analysis_method: string;
  missing_information?: string | null;
  is_verified_by_human: boolean;
  analyzed_at: string;
}

export interface ResearchJob {
  id: string;
  company_id: string;
  status: string;
  attempts?: number;
  max_attempts?: number;
  progress_pct?: number;
  current_step?: string | null;
  next_retry_at?: string | null;
  cancelled_at?: string | null;
  pages_crawled: number;
  evidence_found: number;
  signals_found: number;
  missing_information: string[];
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface CompanyDetail extends Company {
  sources: Array<{ id: string; source_type: string; url: string; title?: string | null; created_at: string }>;
  evidence: Evidence[];
  signals: OperationalSignal[];
  research_jobs: ResearchJob[];
}

export interface Lead {
  id: string;
  company_id: string;
  company_name: string;
  company_domain: string;
  industry: string;
  research_status: string;
  pipeline_stage: string;
  current_score: number;
  priority: "high" | "medium" | "low" | "unqualified";
  is_human_approved: boolean;
  is_manual_override: boolean;
  override_reason?: string | null;
  disqualification_reason?: string | null;
  score_breakdown: Record<string, { points?: number; max?: number; penalty?: number; count?: number; reason?: string } | string[] | number>;
  missing_evidence: string[];
  negative_evidence?: Array<{ phrase?: string; category?: string; reason?: string; penalty?: number; excerpt?: string; source_url?: string }>;
  signal_count: number;
  evidence_count: number;
  primary_contact_name?: string | null;
  primary_contact_title?: string | null;
  outreach_status?: string | null;
  last_contacted_at?: string | null;
  next_follow_up_at?: string | null;
  updated_at: string;
}

export interface Contact {
  id: string;
  company_id: string;
  company_name?: string | null;
  full_name: string;
  job_title: string;
  public_profile_url?: string | null;
  email?: string | null;
  data_source: string;
  verification_status: string;
  collected_at: string;
  relevance: string;
  relevance_rationale?: string | null;
  associated_workflow?: string | null;
  apollo_person_id?: string | null;
  hubspot_contact_id?: string | null;
}

export interface OutreachDraft {
  id: string;
  company_id: string;
  company_name?: string | null;
  lead_id?: string | null;
  contact_id?: string | null;
  contact_name?: string | null;
  contact_title?: string | null;
  subject: string;
  email_body: string;
  linkedin_intro: string;
  follow_up_body: string;
  targeting_reason: string;
  evidence_used: Array<{ evidence_id: string; source_url: string; page_type: string; excerpt: string }>;
  generation_method: string;
  status: "draft" | "approved" | "sent" | "sent_manual" | "replied" | "rejected" | "archived";
  delivery_status?: string | null;
  is_mock_send?: boolean;
  sending_provider?: string | null;
  rejected_reason?: string | null;
  version_number?: number;
  reply_sentiment?: string | null;
  approved_at?: string | null;
  sent_at?: string | null;
  follow_up_due_at?: string | null;
  created_at: string;
}

export interface PipelineBoardStage {
  key: string;
  label: string;
  position: number;
  is_terminal: boolean;
  items: Array<{
    lead_id: string;
    company_id: string;
    company_name: string;
    domain: string;
    industry: string;
    score: number;
    priority: string;
    pipeline_stage: string;
    is_human_approved: boolean;
    disqualification_reason?: string | null;
    deal_value_usd?: number | null;
    next_follow_up_at?: string | null;
  }>;
}

export interface IntegrationItem {
  id: string;
  provider: string;
  is_enabled: boolean;
  status: string;
  capabilities: string[];
  credits_used_today: number;
  daily_credit_limit?: number | null;
  last_sync_at?: string | null;
  last_error?: string | null;
  config: Record<string, unknown>;
}

export interface DashboardMetrics {
  total_companies: number;
  qualified_leads: number;
  high_priority_prospects: number;
  decision_makers_identified: number;
  outreach_drafts: number;
  emails_sent: number;
  actual_emails_sent?: number;
  mock_emails_sent?: number;
  replies: number;
  positive_replies: number;
  meetings: number;
  opportunities: number;
  won_customers: number;
  lead_generation_over_time: Array<{ date: string; discovered: number; qualified: number }>;
  qualification_funnel: Array<{ stage: string; count: number }>;
  outreach_performance: Array<{ metric: string; count: number }>;
  industry_distribution: Array<{ industry: string; count: number }>;
  conversion_rates: Record<string, number | null>;
}
