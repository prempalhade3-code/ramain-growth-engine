"""step2_deep_research_profiles

Revision ID: b72e4d9a1c03
Revises: a41f8c2d9e02
Create Date: 2026-12-19 12:38:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b72e4d9a1c03"
down_revision: Union[str, None] = "a41f8c2d9e02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Companies: structured research profile & 25/25/20/15/15 fit scoring
    op.add_column("companies", sa.Column("research_score", sa.Integer(), nullable=True))
    op.add_column("companies", sa.Column("research_fit_tier", sa.String(length=40), nullable=True))
    op.add_column("companies", sa.Column("research_confidence", sa.String(length=20), nullable=True))
    op.add_column(
        "companies",
        sa.Column("research_score_breakdown", sa.JSON(), nullable=False, server_default="{}"),
    )
    op.add_column("companies", sa.Column("research_conclusion", sa.Text(), nullable=True))
    op.add_column(
        "companies",
        sa.Column("research_profile_json", sa.JSON(), nullable=False, server_default="{}"),
    )
    op.add_column(
        "companies",
        sa.Column("research_score_override", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("companies", sa.Column("research_score_override_reason", sa.Text(), nullable=True))
    op.create_index("ix_companies_research_score", "companies", ["research_score"], unique=False)
    op.create_index("ix_companies_research_fit_tier", "companies", ["research_fit_tier"], unique=False)

    # Evidence: full Step 2 provenance & epistemic level (DIRECT / INDIRECT / HYPOTHESIS)
    op.add_column("evidence", sa.Column("evidence_title", sa.String(length=300), nullable=True))
    op.add_column(
        "evidence",
        sa.Column("source_type", sa.String(length=64), nullable=False, server_default="website"),
    )
    op.add_column("evidence", sa.Column("publisher", sa.String(length=200), nullable=True))
    op.add_column("evidence", sa.Column("published_at", sa.String(length=64), nullable=True))
    op.add_column(
        "evidence",
        sa.Column("finding_category", sa.String(length=64), nullable=False, server_default="other"),
    )
    op.add_column(
        "evidence",
        sa.Column("confidence_level", sa.String(length=20), nullable=False, server_default="medium"),
    )
    op.add_column(
        "evidence",
        sa.Column("evidence_level", sa.String(length=20), nullable=False, server_default="DIRECT"),
    )
    op.add_column("evidence", sa.Column("workflow_name", sa.String(length=160), nullable=True))
    op.add_column("evidence", sa.Column("research_notes", sa.Text(), nullable=True))
    op.add_column(
        "evidence",
        sa.Column("is_contradictory", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_evidence_finding_category", "evidence", ["finding_category"], unique=False)
    op.create_index("ix_evidence_evidence_level", "evidence", ["evidence_level"], unique=False)

    # Operational Signals: structured workflow & RamAIn opportunity mapping
    op.add_column("operational_signals", sa.Column("workflow_name", sa.String(length=160), nullable=True))
    op.add_column("operational_signals", sa.Column("process_summary", sa.Text(), nullable=True))
    op.add_column("operational_signals", sa.Column("departments_roles", sa.String(length=300), nullable=True))
    op.add_column("operational_signals", sa.Column("employee_tasks", sa.Text(), nullable=True))
    op.add_column("operational_signals", sa.Column("systems_involved", sa.String(length=300), nullable=True))
    op.add_column("operational_signals", sa.Column("manual_indicators", sa.Text(), nullable=True))
    op.add_column("operational_signals", sa.Column("expected_benefit", sa.Text(), nullable=True))
    op.add_column(
        "operational_signals",
        sa.Column("feasibility", sa.String(length=40), nullable=False, server_default="unknown"),
    )
    op.add_column(
        "operational_signals",
        sa.Column("evidence_level", sa.String(length=20), nullable=False, server_default="HYPOTHESIS"),
    )

    # ScoringConfig: configurable research fit weights (25/25/20/15/15)
    op.add_column(
        "scoring_configs",
        sa.Column(
            "research_weights",
            sa.JSON(),
            nullable=False,
            server_default='{"workflow_relevance": 25, "evidence_strength": 25, "capability_fit": 20, "complexity_scale": 15, "tech_friction": 15}',
        ),
    )


def downgrade() -> None:
    with op.batch_alter_table("scoring_configs") as batch_op:
        batch_op.drop_column("research_weights")

    with op.batch_alter_table("operational_signals") as batch_op:
        batch_op.drop_column("evidence_level")
        batch_op.drop_column("feasibility")
        batch_op.drop_column("expected_benefit")
        batch_op.drop_column("manual_indicators")
        batch_op.drop_column("systems_involved")
        batch_op.drop_column("employee_tasks")
        batch_op.drop_column("departments_roles")
        batch_op.drop_column("process_summary")
        batch_op.drop_column("workflow_name")

    op.drop_index("ix_evidence_evidence_level", table_name="evidence")
    op.drop_index("ix_evidence_finding_category", table_name="evidence")
    with op.batch_alter_table("evidence") as batch_op:
        batch_op.drop_column("is_contradictory")
        batch_op.drop_column("research_notes")
        batch_op.drop_column("workflow_name")
        batch_op.drop_column("evidence_level")
        batch_op.drop_column("confidence_level")
        batch_op.drop_column("finding_category")
        batch_op.drop_column("published_at")
        batch_op.drop_column("publisher")
        batch_op.drop_column("source_type")
        batch_op.drop_column("evidence_title")

    op.drop_index("ix_companies_research_fit_tier", table_name="companies")
    op.drop_index("ix_companies_research_score", table_name="companies")
    with op.batch_alter_table("companies") as batch_op:
        batch_op.drop_column("research_score_override_reason")
        batch_op.drop_column("research_score_override")
        batch_op.drop_column("research_profile_json")
        batch_op.drop_column("research_conclusion")
        batch_op.drop_column("research_score_breakdown")
        batch_op.drop_column("research_confidence")
        batch_op.drop_column("research_fit_tier")
        batch_op.drop_column("research_score")
