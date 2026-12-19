"""Company discovery, research jobs, observed evidence, and operational signal schemas."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class CompanyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    website: Optional[str] = Field(default=None, max_length=500)
    industry: str = Field(default="Insurance", max_length=120)
    sub_industry: Optional[str] = None
    insurance_category: Optional[str] = None
    business_type: Optional[str] = None
    us_presence: Optional[str] = None
    relevance_classification: Optional[str] = None
    relevance_reason: Optional[str] = None
    discovery_evidence: Optional[str] = None
    scale_indicator: Optional[str] = None
    external_id: Optional[str] = None
    country: str = Field(default="United States", max_length=100)
    location: Optional[str] = None
    description: Optional[str] = None
    employee_count: Optional[int] = Field(default=None, ge=1)
    size_band: Optional[str] = None
    discovery_source: str = Field(default="manual", max_length=80)
    source_url: Optional[str] = None
    apollo_org_id: Optional[str] = None


class CompanyUpdate(BaseModel):
    name: Optional[str] = None
    website: Optional[str] = None
    industry: Optional[str] = None
    sub_industry: Optional[str] = None
    country: Optional[str] = None
    location: Optional[str] = None
    description: Optional[str] = None
    employee_count: Optional[int] = Field(default=None, ge=1)
    size_band: Optional[str] = None
    qualification_status: Optional[str] = None


class UrlImportItem(BaseModel):
    url: str
    name: Optional[str] = None
    industry: Optional[str] = "Insurance"
    country: Optional[str] = "United States"


class UrlBatchImportRequest(BaseModel):
    items: List[UrlImportItem] = Field(min_length=1, max_length=100)
    trigger_research: bool = False


class ImportSummaryResponse(BaseModel):
    imported_count: int
    duplicate_count: int
    error_count: int
    imported_company_ids: List[uuid.UUID]
    duplicates: List[str]
    errors: List[str]


class EvidenceResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    source_url: str
    evidence_title: Optional[str] = None
    source_type: str = "website"
    publisher: Optional[str] = None
    published_at: Optional[str] = None
    page_title: Optional[str] = None
    page_type: str
    finding_category: str = "other"
    confidence_level: str = "medium"
    evidence_level: str = "DIRECT"
    workflow_name: Optional[str] = None
    research_notes: Optional[str] = None
    is_contradictory: bool = False
    observed_fact: str
    excerpt: str
    extraction_method: str
    verification_status: str = "observed"
    observed_at: datetime

    model_config = {"from_attributes": True}


class OperationalSignalResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    evidence_id: Optional[uuid.UUID] = None
    signal_category: str
    workflow_name: Optional[str] = None
    process_summary: Optional[str] = None
    departments_roles: Optional[str] = None
    employee_tasks: Optional[str] = None
    systems_involved: Optional[str] = None
    manual_indicators: Optional[str] = None
    expected_benefit: Optional[str] = None
    feasibility: str = "unknown"
    evidence_level: str = "HYPOTHESIS"
    possible_problem: str
    ramain_use_case: str
    confidence_level: str
    confidence_score: float
    analysis_method: str
    missing_information: Optional[str] = None
    is_verified_by_human: bool
    analyzed_at: datetime

    model_config = {"from_attributes": True}


class ResearchJobResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    status: str
    attempts: int = 0
    max_attempts: int = 3
    progress_pct: int = 0
    current_step: Optional[str] = None
    next_retry_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    pages_crawled: int
    evidence_found: int
    signals_found: int
    missing_information: List[str]
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class CompanySourceResponse(BaseModel):
    id: uuid.UUID
    source_type: str
    url: str
    title: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class CompanyResponse(BaseModel):
    id: uuid.UUID
    name: str
    website: str
    domain: str
    industry: str
    sub_industry: Optional[str] = None
    insurance_category: Optional[str] = None
    business_type: Optional[str] = None
    us_presence: str = "unknown"
    relevance_classification: str = "needs_review"
    relevance_reason: Optional[str] = None
    discovery_source_url: Optional[str] = None
    discovery_evidence: Optional[str] = None
    scale_indicator: Optional[str] = None
    external_id: Optional[str] = None
    is_incomplete: bool = False
    missing_fields: List[str] = []
    country: str
    location: Optional[str] = None
    description: Optional[str] = None
    employee_count: Optional[int] = None
    size_band: Optional[str] = None
    discovery_source: str
    research_status: str
    research_score: Optional[int] = None
    research_fit_tier: Optional[str] = None
    research_confidence: Optional[str] = None
    research_score_breakdown: Dict[str, Any] = {}
    research_conclusion: Optional[str] = None
    research_profile_json: Dict[str, Any] = {}
    research_score_override: bool = False
    research_score_override_reason: Optional[str] = None
    qualification_status: str
    apollo_org_id: Optional[str] = None
    hubspot_company_id: Optional[str] = None
    clay_enriched_at: Optional[datetime] = None
    last_researched_at: Optional[datetime] = None
    discovered_at: datetime
    lead_id: Optional[uuid.UUID] = None
    lead_score: Optional[int] = None
    priority: Optional[str] = None
    pipeline_stage: Optional[str] = None

    model_config = {"from_attributes": True}


class CompanyDetailResponse(CompanyResponse):
    sources: List[CompanySourceResponse] = []
    evidence: List[EvidenceResponse] = []
    signals: List[OperationalSignalResponse] = []
    research_jobs: List[ResearchJobResponse] = []


class ManualEvidenceCreate(BaseModel):
    source_url: str = Field(min_length=3, max_length=1000)
    page_type: str = Field(default="manual", max_length=64)
    observed_fact: str = Field(min_length=10)
    excerpt: str = Field(min_length=10)
    reanalyze_signals: bool = True


class BulkCompanyImportItem(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    website: Optional[str] = Field(default=None, max_length=500)
    industry: Optional[str] = "Insurance"
    sub_industry: Optional[str] = None
    insurance_category: Optional[str] = None
    business_type: Optional[str] = None
    us_presence: Optional[str] = None
    relevance_classification: Optional[str] = None
    relevance_reason: Optional[str] = None
    discovery_evidence: Optional[str] = None
    scale_indicator: Optional[str] = None
    external_id: Optional[str] = None
    country: Optional[str] = "United States"
    location: Optional[str] = None
    description: Optional[str] = None
    employee_count: Optional[int] = Field(default=None, ge=1)
    size_band: Optional[str] = None
    discovery_source: str = Field(default="discovery_import", max_length=80)
    source_url: Optional[str] = None
    apollo_org_id: Optional[str] = None


class BulkCompanyImportRequest(BaseModel):
    items: List[BulkCompanyImportItem] = Field(min_length=1, max_length=100)
    trigger_research: bool = False


class BatchResearchRequest(BaseModel):
    mode: str = Field(default="selected", pattern="^(selected|all_eligible|retry_failed|refresh_outdated)$")
    company_ids: List[uuid.UUID] = []
    stale_days: int = Field(default=30, ge=1, le=365)
    limit: int = Field(default=50, ge=1, le=200)


class ResearchScoreOverrideRequest(BaseModel):
    score: int = Field(ge=0, le=100)
    reason: str = Field(min_length=5, max_length=500)


class ResearchWeightsSchema(BaseModel):
    workflow_relevance: int = Field(ge=0, le=100)
    evidence_strength: int = Field(ge=0, le=100)
    capability_fit: int = Field(ge=0, le=100)
    complexity_scale: int = Field(ge=0, le=100)
    tech_friction: int = Field(ge=0, le=100)


class DiscoverySearchRequest(BaseModel):
    industry: Optional[str] = None
    insurance_category: Optional[str] = None  # pc_carrier | mga | tpa | insurance_brokerage | claims_management
    country: str = "United States"
    keywords: List[str] = []
    business_categories: List[str] = []
    domain: Optional[str] = None
    size_band: Optional[str] = None
    employee_range: Optional[str] = None
    workflows: List[str] = []
    resolve_websites: bool = False
    source: str = "internal"  # internal | texas_tdi | wikidata | sec_edgar | apollo
    per_page: int = Field(default=25, ge=1, le=50)
    page: int = Field(default=1, ge=1)
