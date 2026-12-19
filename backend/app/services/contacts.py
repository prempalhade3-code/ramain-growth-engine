"""Decision-maker targeting, creation, deduplication, and workflow-title mapping."""

import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company, OperationalSignal
from app.models.crm import Contact, Lead
from app.services.scoring import recalculate_lead_score

WORKFLOW_TITLE_MAP: Dict[str, List[str]] = {
    "insurance": [
        "Head of Insurance Operations",
        "Head of Underwriting",
        "Chief Operating Officer",
        "VP of Operations",
        "Director of Operations",
    ],
    "invoice": [
        "VP of Finance",
        "Head of Accounts Payable",
        "Controller",
        "Chief Operating Officer",
        "Head of Automation",
    ],
    "mortgage": [
        "VP of Operations",
        "Head of Loan Operations",
        "Chief Operating Officer",
        "Chief Information Officer",
    ],
    "healthcare": [
        "VP of Revenue Cycle",
        "Head of Commercial Operations",
        "Chief Operating Officer",
        "Head of Business Process Transformation",
    ],
    "default": [
        "Chief Operating Officer",
        "VP of Operations",
        "Head of Operations",
        "Head of Automation",
        "Chief Information Officer",
        "Chief Technology Officer",
        "Founder / CEO",
    ],
}


def recommend_target_titles(industry: str, signals: List[OperationalSignal]) -> List[str]:
    """Select relevant decision-maker titles based on company industry and detected workflows."""
    combined = f"{industry} " + " ".join(
        f"{s.possible_problem} {s.ramain_use_case}" for s in signals
    ).lower()

    if any(k in combined for k in ["insurance", "underwriting", "carrier", "broker", "claims", "mga", "tpa"]):
        return WORKFLOW_TITLE_MAP["insurance"]
    if any(k in combined for k in ["invoice", "accounts payable", "ap ", "supplier", "reconciliation"]):
        return WORKFLOW_TITLE_MAP["invoice"]
    if any(k in combined for k in ["mortgage", "loan", "servicing", "escrow"]):
        return WORKFLOW_TITLE_MAP["mortgage"]
    if any(k in combined for k in ["pharma", "healthcare", "revenue cycle", "prior auth", "medical billing"]):
        return WORKFLOW_TITLE_MAP["healthcare"]
    return WORKFLOW_TITLE_MAP["default"]


async def create_contact_for_company(
    db: AsyncSession,
    team_id: uuid.UUID,
    company_id: uuid.UUID,
    full_name: str,
    job_title: str,
    public_profile_url: Optional[str] = None,
    email: Optional[str] = None,
    data_source: str = "manual",
    verification_status: str = "unverified",
    relevance: str = "primary",
    associated_workflow: Optional[str] = None,
    apollo_person_id: Optional[str] = None,
    actor_user_id: Optional[uuid.UUID] = None,
) -> Contact:
    """Create a contact if not duplicate (by email or name+title) and update lead score."""
    clean_name = full_name.strip()
    clean_title = job_title.strip()
    clean_email = email.strip().lower() if email else None

    if clean_email:
        existing = await db.execute(
            select(Contact).where(
                Contact.team_id == team_id,
                Contact.company_id == company_id,
                Contact.email == clean_email,
                Contact.is_deleted.is_(False),
            )
        )
        found = existing.scalar_one_or_none()
        if found is not None:
            return found

    existing_name = await db.execute(
        select(Contact).where(
            Contact.team_id == team_id,
            Contact.company_id == company_id,
            Contact.full_name == clean_name,
            Contact.job_title == clean_title,
            Contact.is_deleted.is_(False),
        )
    )
    found_by_name = existing_name.scalar_one_or_none()
    if found_by_name is not None:
        return found_by_name

    contact = Contact(
        team_id=team_id,
        company_id=company_id,
        full_name=clean_name,
        job_title=clean_title,
        public_profile_url=public_profile_url,
        email=clean_email,
        data_source=data_source,
        verification_status=verification_status,
        collected_at=datetime.now(timezone.utc),
        relevance=relevance,
        associated_workflow=associated_workflow,
        apollo_person_id=apollo_person_id,
    )
    db.add(contact)
    await db.flush()

    lead_res = await db.execute(
        select(Lead).where(Lead.team_id == team_id, Lead.company_id == company_id)
    )
    lead = lead_res.scalar_one_or_none()
    if lead is not None and lead.primary_contact_id is None:
        lead.primary_contact_id = contact.id

    await recalculate_lead_score(db=db, team_id=team_id, company_id=company_id, actor_user_id=actor_user_id)
    return contact
