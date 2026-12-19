"""Outreach draft generation, editing, approval, and reply tracking schemas."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class GenerateOutreachRequest(BaseModel):
    company_id: uuid.UUID
    contact_id: Optional[uuid.UUID] = None
    signal_id: Optional[uuid.UUID] = None
    custom_angle: Optional[str] = None


class OutreachDraftUpdate(BaseModel):
    subject: Optional[str] = Field(default=None, max_length=300)
    email_body: Optional[str] = None
    linkedin_intro: Optional[str] = None
    follow_up_body: Optional[str] = None
    follow_up_due_at: Optional[datetime] = None


class OutreachReplyRequest(BaseModel):
    sentiment: str = Field(pattern="^(positive|neutral|negative)$")
    summary: str = Field(min_length=2, max_length=1000)
    meeting_booked: bool = False


class OutreachDraftResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    company_name: Optional[str] = None
    lead_id: Optional[uuid.UUID] = None
    contact_id: Optional[uuid.UUID] = None
    contact_name: Optional[str] = None
    contact_title: Optional[str] = None
    subject: str
    email_body: str
    linkedin_intro: str
    follow_up_body: str
    targeting_reason: str
    evidence_used: List[Dict[str, Any]]
    generation_method: str
    status: str
    delivery_status: Optional[str] = None
    is_mock_send: bool = False
    sending_provider: Optional[str] = None
    rejected_reason: Optional[str] = None
    version_number: int = 1
    reply_sentiment: Optional[str] = None
    approved_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None
    follow_up_due_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class OutreachActivityResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    lead_id: Optional[uuid.UUID] = None
    activity_type: str
    channel: str
    outcome: Optional[str] = None
    summary: str
    occurred_at: datetime

    model_config = {"from_attributes": True}
