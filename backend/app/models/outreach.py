"""Outreach campaigns, generated drafts, and outreach activity logs."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin


class OutreachCampaign(Base, UUIDTimestampMixin):
    __tablename__ = "outreach_campaigns"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    target_industry: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    target_workflow: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="active", nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class OutreachDraft(Base, UUIDTimestampMixin):
    __tablename__ = "outreach_drafts"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    campaign_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("outreach_campaigns.id", ondelete="SET NULL"), nullable=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lead_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True
    )
    contact_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    email_body: Mapped[str] = mapped_column(Text, nullable=False)
    linkedin_intro: Mapped[str] = mapped_column(Text, nullable=False)
    follow_up_body: Mapped[str] = mapped_column(Text, nullable=False)
    targeting_reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_used: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    generation_method: Mapped[str] = mapped_column(String(40), default="template_evidence", nullable=False)
    status: Mapped[str] = mapped_column(
        String(40), default="draft", nullable=False, index=True
    )  # draft | approved | sent_manual | replied | archived
    reply_sentiment: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)  # positive | neutral | negative
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    follow_up_due_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    evidence_claims: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), default="email", nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    sending_provider: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    sender_email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    recipient_email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    provider_message_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    provider_thread_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    delivery_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    send_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rejected_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_mock_send: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class OutreachActivity(Base, UUIDTimestampMixin):
    __tablename__ = "outreach_activities"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    draft_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    lead_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), nullable=True, index=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    contact_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True
    )
    actor_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    activity_type: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True
    )  # draft_generated | draft_approved | sent_manual | reply_logged | meeting_booked | stage_changed
    channel: Mapped[str] = mapped_column(String(40), default="email", nullable=False)
    outcome: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)  # positive | neutral | negative | meeting_booked
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
