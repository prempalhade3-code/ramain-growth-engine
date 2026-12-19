"""Extended GTM lifecycle models: Job Postings, Buying Intent, Outreach Versions, Replies, Meetings, Suppression."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin


class JobPosting(Base, UUIDTimestampMixin):
    __tablename__ = "job_postings"
    __table_args__ = (
        UniqueConstraint("team_id", "company_id", "content_hash", name="uq_job_posting_hash"),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    department: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    posting_url: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    ats_provider: Mapped[str] = mapped_column(
        String(40), default="manual", nullable=False
    )  # greenhouse | lever | ashby | careers_page | manual
    external_job_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    published_at: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_description: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(32), default="pending_review", nullable=False
    )  # pending_review | approved | rejected


class JobResponsibility(Base, UUIDTimestampMixin):
    __tablename__ = "job_responsibilities"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_posting_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("job_postings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True
    )
    quoted_passage: Mapped[str] = mapped_column(Text, nullable=False)
    workflow_category: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    action_performed: Mapped[str] = mapped_column(String(160), nullable=False)
    system_mentioned: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    evidence_level: Mapped[str] = mapped_column(
        String(20), default="DIRECT", nullable=False
    )  # DIRECT | INDIRECT | HYPOTHESIS
    confidence_level: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    relevance_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(32), default="pending_review", nullable=False
    )  # pending_review | approved | rejected


class BuyingIntentSignal(Base, UUIDTimestampMixin):
    __tablename__ = "buying_intent_signals"
    __table_args__ = (
        UniqueConstraint("team_id", "company_id", "content_hash", name="uq_intent_signal_hash"),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    signal_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    source_url: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    supporting_excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    strength: Mapped[str] = mapped_column(
        String(20), default="medium", nullable=False
    )  # weak | medium | strong
    confidence_level: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_relevant_to_ramain: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


class OutreachVersion(Base, UUIDTimestampMixin):
    __tablename__ = "outreach_versions"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    draft_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    email_body: Mapped[str] = mapped_column(Text, nullable=False)
    linkedin_intro: Mapped[str] = mapped_column(Text, nullable=False)
    follow_up_body: Mapped[str] = mapped_column(Text, nullable=False)
    status_at_snapshot: Mapped[str] = mapped_column(String(40), nullable=False)
    edited_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    change_note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)


class Reply(Base, UUIDTimestampMixin):
    __tablename__ = "replies"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    contact_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    draft_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("outreach_drafts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    lead_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL"), nullable=True
    )
    sender_email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    recipient_email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    message_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    thread_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ingestion_source: Mapped[str] = mapped_column(
        String(40), default="manual", nullable=False
    )  # manual | gmail | smtp | mock
    classification: Mapped[str] = mapped_column(String(40), default="unknown", nullable=False, index=True)
    classification_confidence: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    classification_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_next_action: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_response: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(32), default="needs_review", nullable=False
    )  # needs_review | reviewed | actioned | dismissed


class Meeting(Base, UUIDTimestampMixin):
    __tablename__ = "meetings"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lead_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL"), nullable=True
    )
    contact_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True
    )
    owner_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    participants: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    timezone: Mapped[str] = mapped_column(String(64), default="America/New_York", nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    meeting_source: Mapped[str] = mapped_column(
        String(40), default="manual", nullable=False
    )  # manual | google_calendar | reply_conversion
    status: Mapped[str] = mapped_column(
        String(32), default="scheduled", nullable=False, index=True
    )  # scheduled | confirmed | completed | cancelled | rescheduled | no_show
    agenda: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    outcome: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    next_steps: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    follow_up_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    external_event_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)


class SuppressionEntry(Base, UUIDTimestampMixin):
    __tablename__ = "suppression_list"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True, index=True)
    domain: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    contact_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str] = mapped_column(
        String(40), default="unsubscribe", nullable=False
    )  # unsubscribe | do_not_contact | bounce | negative_response | manual
    source: Mapped[str] = mapped_column(String(64), default="manual", nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
