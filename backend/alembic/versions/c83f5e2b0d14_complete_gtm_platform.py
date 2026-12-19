"""complete_gtm_platform

Revision ID: c83f5e2b0d14
Revises: b72e4d9a1c03
Create Date: 2026-12-19 14:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c83f5e2b0d14"
down_revision: Union[str, None] = "b72e4d9a1c03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Companies: domain verification, enrichment & separate qualification
    op.add_column("companies", sa.Column("domain_verification_status", sa.String(24), nullable=False, server_default="unverified"))
    op.add_column("companies", sa.Column("domain_source", sa.String(80), nullable=True))
    op.add_column("companies", sa.Column("redirect_warning", sa.Text(), nullable=True))
    op.add_column("companies", sa.Column("parent_company", sa.String(255), nullable=True))
    op.add_column("companies", sa.Column("subsidiaries", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("companies", sa.Column("account_fit_score", sa.Integer(), nullable=True))
    op.add_column("companies", sa.Column("buying_intent_score", sa.Integer(), nullable=True))
    op.add_column("companies", sa.Column("priority_tier", sa.String(32), nullable=True))
    op.add_column("companies", sa.Column("qualification_decision", sa.String(32), nullable=True))
    op.add_column("companies", sa.Column("qualification_reason", sa.Text(), nullable=True))
    op.add_column("companies", sa.Column("next_recommended_action", sa.Text(), nullable=True))
    op.add_column("companies", sa.Column("research_completeness_pct", sa.Integer(), nullable=False, server_default="0"))
    op.create_index("ix_companies_domain_verification_status", "companies", ["domain_verification_status"])
    op.create_index("ix_companies_account_fit_score", "companies", ["account_fit_score"])
    op.create_index("ix_companies_buying_intent_score", "companies", ["buying_intent_score"])
    op.create_index("ix_companies_priority_tier", "companies", ["priority_tier"])

    # Contacts: department, seniority, relevance scoring, suppression
    op.add_column("contacts", sa.Column("department", sa.String(100), nullable=True))
    op.add_column("contacts", sa.Column("seniority", sa.String(40), nullable=False, server_default="unknown"))
    op.add_column("contacts", sa.Column("phone", sa.String(64), nullable=True))
    op.add_column("contacts", sa.Column("source_url", sa.String(1000), nullable=True))
    op.add_column("contacts", sa.Column("discovery_method", sa.String(64), nullable=False, server_default="manual"))
    op.add_column("contacts", sa.Column("contact_status", sa.String(40), nullable=False, server_default="discovered"))
    op.add_column("contacts", sa.Column("confidence_level", sa.String(20), nullable=False, server_default="low"))
    op.add_column("contacts", sa.Column("relevance_score", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("contacts", sa.Column("relevance_breakdown", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("contacts", sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("contacts", sa.Column("is_suppressed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("contacts", sa.Column("suppression_reason", sa.String(255), nullable=True))
    op.add_column("contacts", sa.Column("notes", sa.Text(), nullable=True))
    op.create_index("ix_contacts_department", "contacts", ["department"])
    op.create_index("ix_contacts_contact_status", "contacts", ["contact_status"])
    op.create_index("ix_contacts_relevance_score", "contacts", ["relevance_score"])
    op.create_index("ix_contacts_is_suppressed", "contacts", ["is_suppressed"])

    # Deals: full opportunity fields
    op.add_column("deals", sa.Column("primary_contact_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True))
    op.add_column("deals", sa.Column("currency", sa.String(10), nullable=False, server_default="USD"))
    op.add_column("deals", sa.Column("probability", sa.Integer(), nullable=True))
    op.add_column("deals", sa.Column("source", sa.String(80), nullable=True))
    op.add_column("deals", sa.Column("next_action", sa.String(255), nullable=True))
    op.add_column("deals", sa.Column("next_action_date", sa.DateTime(timezone=True), nullable=True))
    op.add_column("deals", sa.Column("notes", sa.Text(), nullable=True))
    op.add_column("deals", sa.Column("loss_reason", sa.Text(), nullable=True))

    # Outreach drafts: claim attribution, versioning & sending metadata
    op.add_column("outreach_drafts", sa.Column("evidence_claims", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("outreach_drafts", sa.Column("channel", sa.String(32), nullable=False, server_default="email"))
    op.add_column("outreach_drafts", sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("outreach_drafts", sa.Column("sending_provider", sa.String(40), nullable=True))
    op.add_column("outreach_drafts", sa.Column("sender_email", sa.String(320), nullable=True))
    op.add_column("outreach_drafts", sa.Column("recipient_email", sa.String(320), nullable=True))
    op.add_column("outreach_drafts", sa.Column("provider_message_id", sa.String(255), nullable=True))
    op.add_column("outreach_drafts", sa.Column("provider_thread_id", sa.String(255), nullable=True))
    op.add_column("outreach_drafts", sa.Column("delivery_status", sa.String(40), nullable=True))
    op.add_column("outreach_drafts", sa.Column("send_error", sa.Text(), nullable=True))
    op.add_column("outreach_drafts", sa.Column("rejected_reason", sa.Text(), nullable=True))
    op.add_column("outreach_drafts", sa.Column("is_mock_send", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index("ix_outreach_drafts_provider_message_id", "outreach_drafts", ["provider_message_id"])

    # New tables
    op.create_table(
        "job_postings",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("team_id", sa.Uuid(as_uuid=True), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("department", sa.String(150), nullable=True),
        sa.Column("location", sa.String(200), nullable=True),
        sa.Column("posting_url", sa.String(1000), nullable=True),
        sa.Column("ats_provider", sa.String(40), nullable=False, server_default="manual"),
        sa.Column("external_job_id", sa.String(120), nullable=True),
        sa.Column("published_at", sa.String(64), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_description", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="pending_review"),
        sa.UniqueConstraint("team_id", "company_id", "content_hash", name="uq_job_posting_hash"),
    )
    op.create_index("ix_job_postings_team_id", "job_postings", ["team_id"])
    op.create_index("ix_job_postings_company_id", "job_postings", ["company_id"])
    op.create_index("ix_job_postings_content_hash", "job_postings", ["content_hash"])

    op.create_table(
        "job_responsibilities",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("team_id", sa.Uuid(as_uuid=True), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_posting_id", sa.Uuid(as_uuid=True), sa.ForeignKey("job_postings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("evidence_id", sa.Uuid(as_uuid=True), sa.ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quoted_passage", sa.Text(), nullable=False),
        sa.Column("workflow_category", sa.String(120), nullable=False),
        sa.Column("action_performed", sa.String(160), nullable=False),
        sa.Column("system_mentioned", sa.String(200), nullable=True),
        sa.Column("evidence_level", sa.String(20), nullable=False, server_default="DIRECT"),
        sa.Column("confidence_level", sa.String(20), nullable=False, server_default="medium"),
        sa.Column("relevance_explanation", sa.Text(), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="pending_review"),
    )
    op.create_index("ix_job_responsibilities_team_id", "job_responsibilities", ["team_id"])
    op.create_index("ix_job_responsibilities_company_id", "job_responsibilities", ["company_id"])
    op.create_index("ix_job_responsibilities_job_posting_id", "job_responsibilities", ["job_posting_id"])
    op.create_index("ix_job_responsibilities_workflow_category", "job_responsibilities", ["workflow_category"])

    op.create_table(
        "buying_intent_signals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("team_id", sa.Uuid(as_uuid=True), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("signal_type", sa.String(80), nullable=False),
        sa.Column("source_url", sa.String(1000), nullable=True),
        sa.Column("supporting_excerpt", sa.Text(), nullable=False),
        sa.Column("published_at", sa.String(64), nullable=True),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("strength", sa.String(20), nullable=False, server_default="medium"),
        sa.Column("confidence_level", sa.String(20), nullable=False, server_default="medium"),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_relevant_to_ramain", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.UniqueConstraint("team_id", "company_id", "content_hash", name="uq_intent_signal_hash"),
    )
    op.create_index("ix_buying_intent_signals_team_id", "buying_intent_signals", ["team_id"])
    op.create_index("ix_buying_intent_signals_company_id", "buying_intent_signals", ["company_id"])
    op.create_index("ix_buying_intent_signals_signal_type", "buying_intent_signals", ["signal_type"])
    op.create_index("ix_buying_intent_signals_content_hash", "buying_intent_signals", ["content_hash"])

    op.create_table(
        "outreach_versions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("team_id", sa.Uuid(as_uuid=True), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("draft_id", sa.Uuid(as_uuid=True), sa.ForeignKey("outreach_drafts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("subject", sa.String(300), nullable=False),
        sa.Column("email_body", sa.Text(), nullable=False),
        sa.Column("linkedin_intro", sa.Text(), nullable=False),
        sa.Column("follow_up_body", sa.Text(), nullable=False),
        sa.Column("status_at_snapshot", sa.String(40), nullable=False),
        sa.Column("edited_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("change_note", sa.String(300), nullable=True),
    )
    op.create_index("ix_outreach_versions_team_id", "outreach_versions", ["team_id"])
    op.create_index("ix_outreach_versions_draft_id", "outreach_versions", ["draft_id"])

    op.create_table(
        "replies",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("team_id", sa.Uuid(as_uuid=True), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("draft_id", sa.Uuid(as_uuid=True), sa.ForeignKey("outreach_drafts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("lead_id", sa.Uuid(as_uuid=True), sa.ForeignKey("leads.id", ondelete="SET NULL"), nullable=True),
        sa.Column("sender_email", sa.String(320), nullable=True),
        sa.Column("recipient_email", sa.String(320), nullable=True),
        sa.Column("subject", sa.String(300), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("message_id", sa.String(255), nullable=True),
        sa.Column("thread_id", sa.String(255), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingestion_source", sa.String(40), nullable=False, server_default="manual"),
        sa.Column("classification", sa.String(40), nullable=False, server_default="unknown"),
        sa.Column("classification_confidence", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("classification_explanation", sa.Text(), nullable=False),
        sa.Column("suggested_next_action", sa.Text(), nullable=False),
        sa.Column("suggested_response", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="needs_review"),
    )
    op.create_index("ix_replies_team_id", "replies", ["team_id"])
    op.create_index("ix_replies_company_id", "replies", ["company_id"])
    op.create_index("ix_replies_contact_id", "replies", ["contact_id"])
    op.create_index("ix_replies_draft_id", "replies", ["draft_id"])
    op.create_index("ix_replies_message_id", "replies", ["message_id"])
    op.create_index("ix_replies_classification", "replies", ["classification"])

    op.create_table(
        "meetings",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("team_id", sa.Uuid(as_uuid=True), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lead_id", sa.Uuid(as_uuid=True), sa.ForeignKey("leads.id", ondelete="SET NULL"), nullable=True),
        sa.Column("contact_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("owner_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("participants", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="America/New_York"),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("meeting_source", sa.String(40), nullable=False, server_default="manual"),
        sa.Column("status", sa.String(32), nullable=False, server_default="scheduled"),
        sa.Column("agenda", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("next_steps", sa.Text(), nullable=True),
        sa.Column("follow_up_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("external_event_id", sa.String(255), nullable=True),
    )
    op.create_index("ix_meetings_team_id", "meetings", ["team_id"])
    op.create_index("ix_meetings_company_id", "meetings", ["company_id"])
    op.create_index("ix_meetings_scheduled_at", "meetings", ["scheduled_at"])
    op.create_index("ix_meetings_status", "meetings", ["status"])

    op.create_table(
        "suppression_list",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("team_id", sa.Uuid(as_uuid=True), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(320), nullable=True),
        sa.Column("domain", sa.String(255), nullable=True),
        sa.Column("contact_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reason", sa.String(40), nullable=False, server_default="unsubscribe"),
        sa.Column("source", sa.String(64), nullable=False, server_default="manual"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_suppression_list_team_id", "suppression_list", ["team_id"])
    op.create_index("ix_suppression_list_email", "suppression_list", ["email"])
    op.create_index("ix_suppression_list_domain", "suppression_list", ["domain"])


def downgrade() -> None:
    op.drop_table("suppression_list")
    op.drop_table("meetings")
    op.drop_table("replies")
    op.drop_table("outreach_versions")
    op.drop_table("buying_intent_signals")
    op.drop_table("job_responsibilities")
    op.drop_table("job_postings")

    op.drop_index("ix_outreach_drafts_provider_message_id", table_name="outreach_drafts")
    for col in [
        "is_mock_send", "rejected_reason", "send_error", "delivery_status",
        "provider_thread_id", "provider_message_id", "recipient_email",
        "sender_email", "sending_provider", "version_number", "channel", "evidence_claims",
    ]:
        op.drop_column("outreach_drafts", col)

    for col in [
        "loss_reason", "notes", "next_action_date", "next_action",
        "source", "probability", "currency", "primary_contact_id",
    ]:
        op.drop_column("deals", col)

    for idx in [
        "ix_contacts_is_suppressed", "ix_contacts_relevance_score",
        "ix_contacts_contact_status", "ix_contacts_department",
    ]:
        op.drop_index(idx, table_name="contacts")
    for col in [
        "notes", "suppression_reason", "is_suppressed", "last_verified_at",
        "relevance_breakdown", "relevance_score", "confidence_level",
        "contact_status", "discovery_method", "source_url", "phone",
        "seniority", "department",
    ]:
        op.drop_column("contacts", col)

    for idx in [
        "ix_companies_priority_tier", "ix_companies_buying_intent_score",
        "ix_companies_account_fit_score", "ix_companies_domain_verification_status",
    ]:
        op.drop_index(idx, table_name="companies")
    for col in [
        "research_completeness_pct", "next_recommended_action", "qualification_reason",
        "qualification_decision", "priority_tier", "buying_intent_score",
        "account_fit_score", "subsidiaries", "parent_company", "redirect_warning",
        "domain_source", "domain_verification_status",
    ]:
        op.drop_column("companies", col)
