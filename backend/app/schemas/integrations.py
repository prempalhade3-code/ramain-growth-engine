"""Integration configuration, sync logs, analytics, and reporting schemas."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class IntegrationUpdateRequest(BaseModel):
    is_enabled: Optional[bool] = None
    daily_credit_limit: Optional[int] = Field(default=None, ge=0)
    config: Optional[Dict[str, Any]] = None


class IntegrationResponse(BaseModel):
    id: uuid.UUID
    provider: str
    is_enabled: bool
    status: str
    capabilities: List[str]
    credits_used_today: int
    daily_credit_limit: Optional[int] = None
    last_sync_at: Optional[datetime] = None
    last_error: Optional[str] = None
    config: Dict[str, Any]

    model_config = {"from_attributes": True}


class IntegrationTestResponse(BaseModel):
    provider: str
    ok: bool
    status: str
    message: str
    details: Dict[str, Any] = {}


class IntegrationSyncLogResponse(BaseModel):
    id: uuid.UUID
    provider: str
    operation: str
    status: str
    records_processed: int
    credits_consumed: int
    error_message: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class HubSpotSyncRequest(BaseModel):
    company_id: uuid.UUID
    sync_contacts: bool = True
    sync_deal: bool = False


class ClayWebhookTriggerRequest(BaseModel):
    company_ids: List[uuid.UUID] = Field(min_length=1, max_length=25)


class ApolloPeopleSearchRequest(BaseModel):
    company_id: uuid.UUID
    titles: List[str] = []
    seniorities: List[str] = []
    department: Optional[str] = None
    location: Optional[str] = None
    page: int = Field(default=1, ge=1)
    per_page: int = Field(default=10, ge=1, le=25)


class ApolloCompanySearchRequest(BaseModel):
    industry: Optional[str] = None
    country: Optional[str] = "United States"
    size_band: Optional[str] = None
    domain: Optional[str] = None
    organization_name: Optional[str] = None
    keywords: List[str] = []
    page: int = Field(default=1, ge=1)
    per_page: int = Field(default=10, ge=1, le=25)
    import_results: bool = True


class ApolloPeopleRevealRequest(BaseModel):
    contact_ids: List[uuid.UUID] = Field(min_length=1, max_length=10)
    confirm_credit_spend: bool = False


class DashboardMetricsResponse(BaseModel):
    total_companies: int
    qualified_leads: int
    high_priority_prospects: int
    decision_makers_identified: int
    outreach_drafts: int
    emails_sent: int
    actual_emails_sent: int = 0
    mock_emails_sent: int = 0
    replies: int
    positive_replies: int
    meetings: int
    opportunities: int
    won_customers: int
    lead_generation_over_time: List[Dict[str, Any]]
    qualification_funnel: List[Dict[str, Any]]
    outreach_performance: List[Dict[str, Any]]
    industry_distribution: List[Dict[str, Any]]
    conversion_rates: Dict[str, Optional[float]]
