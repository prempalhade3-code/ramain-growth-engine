"""Company discovery, public research jobs, observed evidence, and operational signals."""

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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDTimestampMixin


class Company(Base, UUIDTimestampMixin):
    __tablename__ = "companies"
    __table_args__ = (UniqueConstraint("team_id", "domain", name="uq_team_company_domain"),)

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    website: Mapped[str] = mapped_column(String(500), nullable=False)
    domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    industry: Mapped[str] = mapped_column(String(120), default="Other", nullable=False, index=True)
    sub_industry: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    insurance_category: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, index=True
    )  # pc_carrier | mga | tpa | insurance_brokerage | claims_management | other
    business_type: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    us_presence: Mapped[str] = mapped_column(
        String(32), default="unknown", nullable=False, index=True
    )  # verified_us | non_us | unknown
    relevance_classification: Mapped[str] = mapped_column(
        String(32), default="needs_review", nullable=False, index=True
    )  # relevant | needs_review | not_relevant
    relevance_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    discovery_source_url: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    discovery_evidence: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    scale_indicator: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    country: Mapped[str] = mapped_column(String(100), default="United States", nullable=False, index=True)
    location: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    employee_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    size_band: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    discovery_source: Mapped[str] = mapped_column(String(80), default="manual_url", nullable=False, index=True)
    research_status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False, index=True)
    qualification_status: Mapped[str] = mapped_column(String(40), default="unreviewed", nullable=False, index=True)
    apollo_org_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    hubspot_company_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    clay_enriched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_researched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    extra_metadata: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    sources: Mapped[List["CompanySource"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    research_jobs: Mapped[List["ResearchJob"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    evidence_items: Mapped[List["Evidence"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    signals: Mapped[List["OperationalSignal"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )


class CompanySource(Base, UUIDTimestampMixin):
    __tablename__ = "company_sources"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)  # website | careers | apollo | clay | csv | manual
    url: Mapped[str] = mapped_column(String(1000), nullable=False)
    title: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    raw_meta: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    company: Mapped["Company"] = relationship(back_populates="sources")


class ResearchJob(Base, UUIDTimestampMixin):
    __tablename__ = "research_jobs"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    triggered_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(40), default="queued", nullable=False, index=True)  # queued | running | completed | failed | cancelled
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_step: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    pages_crawled: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    evidence_found: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    signals_found: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    missing_information: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    company: Mapped["Company"] = relationship(back_populates="research_jobs")


class Evidence(Base, UUIDTimestampMixin):
    """Stores strictly observed factual excerpts from public sources (never AI assumptions)."""

    __tablename__ = "evidence"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    research_job_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("research_jobs.id", ondelete="SET NULL"), nullable=True
    )
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    page_title: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    page_type: Mapped[str] = mapped_column(String(64), default="general", nullable=False)  # homepage | about | services | careers | case_study | docs | manual
    observed_fact: Mapped[str] = mapped_column(Text, nullable=False)
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(64), default="http_bs4", nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), default="observed", nullable=False)  # observed | verified | rejected
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    company: Mapped["Company"] = relationship(back_populates="evidence_items")
    signals: Mapped[List["OperationalSignal"]] = relationship(back_populates="evidence")


class OperationalSignal(Base, UUIDTimestampMixin):
    """Stores interpreted operational problem hypotheses & RamAIn use-case mappings linked to Evidence."""

    __tablename__ = "operational_signals"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True, index=True
    )
    signal_category: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    possible_problem: Mapped[str] = mapped_column(Text, nullable=False)
    ramain_use_case: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_level: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)  # low | medium | high
    confidence_score: Mapped[float] = mapped_column(Float, default=0.6, nullable=False)
    analysis_method: Mapped[str] = mapped_column(String(40), default="deterministic_nlp", nullable=False)
    missing_information: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_verified_by_human: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    analyzed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    company: Mapped["Company"] = relationship(back_populates="signals")
    evidence: Mapped[Optional["Evidence"]] = relationship(back_populates="signals")
