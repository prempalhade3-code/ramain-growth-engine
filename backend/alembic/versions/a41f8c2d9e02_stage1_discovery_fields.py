"""stage1_discovery_fields

Revision ID: a41f8c2d9e02
Revises: 9c2d4a1e7b01
Create Date: 2026-12-19 12:25:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a41f8c2d9e02"
down_revision: Union[str, None] = "9c2d4a1e7b01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("insurance_category", sa.String(length=64), nullable=True))
    op.add_column("companies", sa.Column("business_type", sa.String(length=120), nullable=True))
    op.add_column(
        "companies",
        sa.Column("us_presence", sa.String(length=32), nullable=False, server_default="unknown"),
    )
    op.add_column(
        "companies",
        sa.Column("relevance_classification", sa.String(length=32), nullable=False, server_default="needs_review"),
    )
    op.add_column("companies", sa.Column("relevance_reason", sa.Text(), nullable=True))
    op.add_column("companies", sa.Column("discovery_source_url", sa.String(length=1000), nullable=True))
    op.add_column("companies", sa.Column("discovery_evidence", sa.Text(), nullable=True))
    op.add_column("companies", sa.Column("scale_indicator", sa.String(length=255), nullable=True))
    op.add_column("companies", sa.Column("external_id", sa.String(length=120), nullable=True))

    op.create_index("ix_companies_insurance_category", "companies", ["insurance_category"], unique=False)
    op.create_index("ix_companies_us_presence", "companies", ["us_presence"], unique=False)
    op.create_index("ix_companies_relevance_classification", "companies", ["relevance_classification"], unique=False)
    op.create_index("ix_companies_external_id", "companies", ["external_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_companies_external_id", table_name="companies")
    op.drop_index("ix_companies_relevance_classification", table_name="companies")
    op.drop_index("ix_companies_us_presence", table_name="companies")
    op.drop_index("ix_companies_insurance_category", table_name="companies")

    with op.batch_alter_table("companies") as batch_op:
        batch_op.drop_column("external_id")
        batch_op.drop_column("scale_indicator")
        batch_op.drop_column("discovery_evidence")
        batch_op.drop_column("discovery_source_url")
        batch_op.drop_column("relevance_reason")
        batch_op.drop_column("relevance_classification")
        batch_op.drop_column("us_presence")
        batch_op.drop_column("business_type")
        batch_op.drop_column("insurance_category")
