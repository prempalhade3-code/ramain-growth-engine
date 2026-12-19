"""Auth, Team, ICP, and Scoring Config schemas."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=200)
    team_name: Optional[str] = Field(default="RamAIn GTM Team", max_length=200)
    job_title: Optional[str] = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class SupabaseExchangeRequest(BaseModel):
    access_token: str
    full_name: Optional[str] = None
    team_name: Optional[str] = "RamAIn GTM Team"


class UserResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    job_title: Optional[str] = None
    is_active: bool
    role: str
    team_id: uuid.UUID
    team_name: str

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class TeamMemberResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    email: EmailStr
    full_name: str
    job_title: Optional[str] = None
    role: str
    created_at: datetime


class InviteMemberRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: str = Field(default="sdr", pattern="^(admin|growth_lead|sdr|viewer)$")
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)


class UpdateMemberRoleRequest(BaseModel):
    role: str = Field(pattern="^(admin|growth_lead|sdr|viewer)$")


class ICPProfileSchema(BaseModel):
    id: Optional[uuid.UUID] = None
    name: str = Field(min_length=2, max_length=200)
    target_countries: List[str]
    target_industries: List[Dict[str, Any]]
    target_company_sizes: List[str]
    target_workflows: List[str]
    target_titles: List[str]
    keywords: List[str]
    notes: Optional[str] = None

    model_config = {"from_attributes": True}


class ScoringConfigSchema(BaseModel):
    weight_repetitive_workflows: int = Field(ge=0, le=100)
    weight_multiple_systems: int = Field(ge=0, le=100)
    weight_operational_hiring: int = Field(ge=0, le=100)
    weight_industry_relevance: int = Field(ge=0, le=100)
    weight_workflow_volume: int = Field(ge=0, le=100)
    weight_decision_maker: int = Field(ge=0, le=100)
    high_priority_threshold: int = Field(ge=1, le=100)
    medium_priority_threshold: int = Field(ge=1, le=99)

    model_config = {"from_attributes": True}


class NotificationPrefsSchema(BaseModel):
    notification_email: Optional[EmailStr] = None
    notify_on_qualified: bool = True
    notify_on_reply: bool = True
    notify_on_follow_up_due: bool = True
    notify_on_integration_error: bool = True
