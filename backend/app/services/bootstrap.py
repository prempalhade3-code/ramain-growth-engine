"""Bootstrap defaults for newly provisioned teams (ICP, Scoring, Pipeline Stages, Integrations)."""

import uuid
from typing import List, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.auth import ICPProfile, ScoringConfig
from app.models.crm import PipelineStage
from app.models.system import Integration

DEFAULT_PIPELINE_STAGES: List[Tuple[str, str, int, bool]] = [
    ("discovered", "Discovered", 1, False),
    ("research_pending", "Research Pending", 2, False),
    ("research_completed", "Research Completed", 3, False),
    ("qualified", "Qualified", 4, False),
    ("decision_maker_identified", "Decision-Maker Identified", 5, False),
    ("outreach_drafted", "Outreach Drafted", 6, False),
    ("outreach_approved", "Outreach Approved", 7, False),
    ("contacted", "Contacted", 8, False),
    ("replied", "Replied", 9, False),
    ("meeting_scheduled", "Meeting Scheduled", 10, False),
    ("opportunity", "Opportunity", 11, False),
    ("won", "Won", 12, True),
    ("lost", "Lost", 13, True),
    ("disqualified", "Disqualified", 14, True),
]

DEFAULT_INDUSTRIES = [
    {
        "priority": 1,
        "name": "Insurance",
        "sub_industries": [
            "Insurance Brokerages",
            "Managing General Agents (MGAs)",
            "Insurance Carriers",
            "Third-Party Administrators (TPAs)",
            "Insurance Operations",
        ],
    },
    {
        "priority": 2,
        "name": "Financial Services",
        "sub_industries": [
            "Mortgage Lenders",
            "Mortgage Servicing",
            "Financial Operations",
            "Loan Processing",
        ],
    },
    {
        "priority": 3,
        "name": "Pharma & Healthcare Operations",
        "sub_industries": [
            "Pharmaceutical Commercial Operations",
            "Healthcare Administration",
            "Revenue-Cycle Management (RCM)",
        ],
    },
    {
        "priority": 4,
        "name": "Enterprise Operations",
        "sub_industries": [
            "Procurement",
            "Logistics & Freight",
            "Marketplaces",
            "Accounts Payable Teams",
        ],
    },
]

DEFAULT_WORKFLOWS = [
    "Insurance application processing",
    "Broker-to-carrier portal data transfer",
    "Insurance underwriting support",
    "Supplier invoice processing & Accounts Payable",
    "Mortgage loan & servicing document workflows",
    "Pharma commercial & healthcare RCM operations",
    "Repetitive back-office work across legacy systems",
]

DEFAULT_TITLES = [
    "Founder / CEO",
    "Chief Operating Officer",
    "Chief Information Officer",
    "Chief Technology Officer",
    "VP of Operations",
    "Head of Operations",
    "Director of Operations",
    "Head of Insurance Operations",
    "Head of Underwriting",
    "VP of Finance",
    "Head of Accounts Payable",
    "Head of Automation",
    "Head of Business Process Transformation",
]


async def bootstrap_team_defaults(db: AsyncSession, team_id: uuid.UUID) -> None:
    """Create initial ICP, ScoringConfig, PipelineStages, and Integration records for a team."""
    settings = get_settings()

    existing_scoring = await db.execute(select(ScoringConfig).where(ScoringConfig.team_id == team_id))
    if existing_scoring.scalar_one_or_none() is None:
        db.add(ScoringConfig(team_id=team_id))

    existing_icp = await db.execute(select(ICPProfile).where(ICPProfile.team_id == team_id))
    if existing_icp.scalar_one_or_none() is None:
        db.add(
            ICPProfile(
                team_id=team_id,
                name="RamAIn US Core ICP",
                is_default=True,
                target_countries=["United States"],
                target_industries=DEFAULT_INDUSTRIES,
                target_company_sizes=["51-200", "201-500", "501-1000", "1001-5000", "5000+"],
                target_workflows=DEFAULT_WORKFLOWS,
                target_titles=DEFAULT_TITLES,
                keywords=[
                    "manual data entry",
                    "portal",
                    "claims processing",
                    "underwriting",
                    "accounts payable",
                    "invoice processing",
                    "loan servicing",
                    "revenue cycle",
                    "reconciliation",
                ],
                notes="Initial US market ICP prioritizing operations-heavy insurance, financial services, pharma/healthcare, and enterprise back-office teams.",
            )
        )

    existing_stages = await db.execute(select(PipelineStage).where(PipelineStage.team_id == team_id))
    if existing_stages.scalars().first() is None:
        for key, label, pos, terminal in DEFAULT_PIPELINE_STAGES:
            db.add(
                PipelineStage(
                    team_id=team_id,
                    key=key,
                    label=label,
                    position=pos,
                    is_terminal=terminal,
                )
            )

    provider_specs = [
        (
            "apollo",
            bool(settings.apollo_api_key),
            ["search_companies", "search_contacts", "enrich_company"],
            settings.apollo_daily_credit_limit,
        ),
        (
            "clay",
            bool(settings.clay_webhook_url),
            ["webhook_outbound", "webhook_inbound", "csv_export_import"],
            None,
        ),
        (
            "hubspot",
            bool(settings.hubspot_access_token),
            ["sync_company", "sync_contact", "sync_deal"],
            None,
        ),
        (
            "n8n",
            bool(settings.n8n_webhook_base_url),
            ["outbound_webhooks", "inbound_callbacks"],
            None,
        ),
        (
            "posthog",
            bool(settings.posthog_api_key),
            ["product_analytics_no_pii"],
            None,
        ),
    ]

    existing_integrations = await db.execute(select(Integration).where(Integration.team_id == team_id))
    existing_map = {row.provider for row in existing_integrations.scalars().all()}
    for provider, has_cred, capabilities, limit in provider_specs:
        if provider not in existing_map:
            db.add(
                Integration(
                    team_id=team_id,
                    provider=provider,
                    is_enabled=has_cred,
                    # Env var presence means "configured" — never claim "connected" until live test succeeds.
                    status="configured" if has_cred else "not_configured",
                    capabilities=capabilities,
                    daily_credit_limit=limit,
                    config={"configured_via_env": has_cred},
                )
            )

    await db.flush()
