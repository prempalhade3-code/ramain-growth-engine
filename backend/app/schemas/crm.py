"""Contacts, Leads, Scoring, Pipeline, Deals, Tasks, and Notes schemas."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, EmailStr, Field


class ContactCreate(BaseModel):
    company_id: uuid.UUID
    full_name: str = Field(min_length=2, max_length=200)
    job_title: str = Field(min_length=2, max_length=200)
    public_profile_url: Optional[str] = None
    email: Optional[EmailStr] = None
    data_source: str = "manual"
    verification_status: str = Field(
        default="unverified",
        pattern="^(unverified|source_verified|user_verified|bounced)$",
    )
    relevance: str = Field(default="primary", pattern="^(primary|secondary|influencer)$")
    relevance_rationale: Optional[str] = None
    associated_workflow: Optional[str] = None


class ContactUpdate(BaseModel):
    full_name: Optional[str] = None
    job_title: Optional[str] = None
    public_profile_url: Optional[str] = None
    email: Optional[EmailStr] = None
    verification_status: Optional[str] = Field(
        default=None, pattern="^(unverified|source_verified|user_verified|bounced)$"
    )
    relevance: Optional[str] = Field(default=None, pattern="^(primary|secondary|influencer)$")
    associated_workflow: Optional[str] = None


class ContactResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    company_name: Optional[str] = None
    full_name: str
    job_title: str
    public_profile_url: Optional[str] = None
    email: Optional[str] = None
    data_source: str
    verification_status: str
    collected_at: datetime
    relevance: str
    relevance_rationale: Optional[str] = None
    associated_workflow: Optional[str] = None
    apollo_person_id: Optional[str] = None
    hubspot_contact_id: Optional[str] = None

    model_config = {"from_attributes": True}


class LeadScoreHistoryResponse(BaseModel):
    id: uuid.UUID
    total_score: int
    priority: str
    breakdown: Dict[str, Any]
    missing_evidence: List[str]
    is_override: bool
    override_reason: Optional[str] = None
    scored_at: datetime

    model_config = {"from_attributes": True}


class LeadResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    company_domain: str
    industry: str
    research_status: str
    pipeline_stage: str
    current_score: int
    priority: str
    is_human_approved: bool
    is_manual_override: bool
    override_reason: Optional[str] = None
    disqualification_reason: Optional[str] = None
    score_breakdown: Dict[str, Any]
    missing_evidence: List[str]
    negative_evidence: List[Dict[str, Any]] = []
    signal_count: int = 0
    evidence_count: int = 0
    primary_contact_name: Optional[str] = None
    primary_contact_title: Optional[str] = None
    outreach_status: Optional[str] = None
    owner_user_id: Optional[uuid.UUID] = None
    last_contacted_at: Optional[datetime] = None
    next_follow_up_at: Optional[datetime] = None
    updated_at: datetime


class ScoreOverrideRequest(BaseModel):
    score: int = Field(ge=0, le=100)
    reason: str = Field(min_length=5, max_length=500)


class LeadApproveRequest(BaseModel):
    approved: bool = True
    disqualification_reason: Optional[str] = None


class LeadStageUpdateRequest(BaseModel):
    pipeline_stage: str
    disqualification_reason: Optional[str] = None
    deal_value_usd: Optional[float] = Field(default=None, ge=0)


class PipelineStageResponse(BaseModel):
    id: uuid.UUID
    key: str
    label: str
    position: int
    is_terminal: bool

    model_config = {"from_attributes": True}


class DealCreate(BaseModel):
    lead_id: uuid.UUID
    title: str = Field(min_length=2, max_length=255)
    value_usd: Optional[float] = Field(default=None, ge=0)
    stage: str = "opportunity"


class DealResponse(BaseModel):
    id: uuid.UUID
    lead_id: uuid.UUID
    company_id: uuid.UUID
    title: str
    stage: str
    value_usd: Optional[float] = None
    status: str
    hubspot_deal_id: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class TaskCreate(BaseModel):
    lead_id: Optional[uuid.UUID] = None
    company_id: Optional[uuid.UUID] = None
    title: str = Field(min_length=2, max_length=255)
    description: Optional[str] = None
    task_type: str = "follow_up"
    due_at: Optional[datetime] = None


class TaskResponse(BaseModel):
    id: uuid.UUID
    lead_id: Optional[uuid.UUID] = None
    company_id: Optional[uuid.UUID] = None
    title: str
    description: Optional[str] = None
    task_type: str
    due_at: Optional[datetime] = None
    status: str
    completed_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class NoteCreate(BaseModel):
    lead_id: Optional[uuid.UUID] = None
    company_id: Optional[uuid.UUID] = None
    content: str = Field(min_length=1, max_length=5000)


class NoteResponse(BaseModel):
    id: uuid.UUID
    lead_id: Optional[uuid.UUID] = None
    company_id: Optional[uuid.UUID] = None
    author_user_id: Optional[uuid.UUID] = None
    content: str
    created_at: datetime

    model_config = {"from_attributes": True}
