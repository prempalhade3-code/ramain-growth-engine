"""durable_jobs_and_quality_fields

Revision ID: 9c2d4a1e7b01
Revises: 72769fe9386a
Create Date: 2026-12-19 12:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9c2d4a1e7b01"
down_revision: Union[str, None] = "72769fe9386a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "research_jobs",
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "research_jobs",
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
    )
    op.add_column(
        "research_jobs",
        sa.Column("progress_pct", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "research_jobs",
        sa.Column("current_step", sa.String(length=120), nullable=True),
    )
    op.add_column(
        "research_jobs",
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "research_jobs",
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.add_column(
        "evidence",
        sa.Column("page_title", sa.String(length=300), nullable=True),
    )
    op.add_column(
        "evidence",
        sa.Column(
            "verification_status",
            sa.String(length=40),
            nullable=False,
            server_default="observed",
        ),
    )

    op.add_column(
        "contacts",
        sa.Column("relevance_rationale", sa.Text(), nullable=True),
    )

    op.add_column(
        "leads",
        sa.Column(
            "negative_evidence",
            sa.JSON(),
            nullable=False,
            server_default="[]",
        ),
    )


def downgrade() -> None:
    with op.batch_alter_table("leads") as batch_op:
        batch_op.drop_column("negative_evidence")

    with op.batch_alter_table("contacts") as batch_op:
        batch_op.drop_column("relevance_rationale")

    with op.batch_alter_table("evidence") as batch_op:
        batch_op.drop_column("verification_status")
        batch_op.drop_column("page_title")

    with op.batch_alter_table("research_jobs") as batch_op:
        batch_op.drop_column("cancelled_at")
        batch_op.drop_column("next_retry_at")
        batch_op.drop_column("current_step")
        batch_op.drop_column("progress_pct")
        batch_op.drop_column("max_attempts")
        batch_op.drop_column("attempts")
