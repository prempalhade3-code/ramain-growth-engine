"""Identity, team membership, ICP configuration, and scoring configuration models."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDTimestampMixin


class User(Base, UUIDTimestampMixin):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    supabase_uid: Mapped[Optional[str]] = mapped_column(String(128), unique=True, nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    job_title: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    memberships: Mapped[List["TeamMember"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class Team(Base, UUIDTimestampMixin):
    __tablename__ = "teams"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    notification_email: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    notification_prefs: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    members: Mapped[List["TeamMember"]] = relationship(
        back_populates="team",
        cascade="all, delete-orphan",
    )


class TeamMember(Base, UUIDTimestampMixin):
    __tablename__ = "team_members"
    __table_args__ = (UniqueConstraint("team_id", "user_id", name="uq_team_member"),)

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(40), default="admin", nullable=False)  # admin | growth_lead | sdr | viewer

    team: Mapped["Team"] = relationship(back_populates="members")
    user: Mapped["User"] = relationship(back_populates="memberships")


class ICPProfile(Base, UUIDTimestampMixin):
    __tablename__ = "icp_profiles"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    target_countries: Mapped[List[str]] = mapped_column(JSON, default=lambda: ["United States"], nullable=False)
    target_industries: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    target_company_sizes: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    target_workflows: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    target_titles: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    keywords: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class ScoringConfig(Base, UUIDTimestampMixin):
    __tablename__ = "scoring_configs"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    weight_repetitive_workflows: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    weight_multiple_systems: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    weight_operational_hiring: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    weight_industry_relevance: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    weight_workflow_volume: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    weight_decision_maker: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    high_priority_threshold: Mapped[int] = mapped_column(Integer, default=75, nullable=False)
    medium_priority_threshold: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    research_weights: Mapped[Dict[str, int]] = mapped_column(
        JSON,
        default=lambda: {
            "workflow_relevance": 25,
            "evidence_strength": 25,
            "capability_fit": 20,
            "complexity_scale": 15,
            "tech_friction": 15,
        },
        nullable=False,
    )
