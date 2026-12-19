"""Separate Account Qualification & Buying-Intent scoring engine (distinct from Research Fit)."""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company, Evidence, OperationalSignal
from app.models.crm import Contact, Lead
from app.models.gtm import BuyingIntentSignal, JobPosting, JobResponsibility

DEFAULT_QUALIFICATION_THRESHOLDS = {
    "tier_1_fit_min": 65,
    "tier_1_intent_min": 40,
    "tier_2_fit_min": 45,
    "tier_3_fit_min": 25,
}


def compute_buying_intent_score(signals: List[BuyingIntentSignal]) -> int:
    """Calculate buying-intent score (0-100) strictly from current, relevant, evidence-backed signals."""
    active = [s for s in signals if s.is_current and s.is_relevant_to_ramain]
    if not active:
        return 0
    weights = {"strong": 30, "medium": 18, "weak": 8}
    conf_mult = {"high": 1.0, "medium": 0.85, "low": 0.6}
    total = 0.0
    for sig in active:
        total += weights.get(sig.strength, 12) * conf_mult.get(sig.confidence_level, 0.75)
    return min(100, int(round(total)))


def compute_research_completeness(
    company: Company,
    evidence_count: int,
    direct_count: int,
    job_count: int,
    contact_count: int,
    verified_contact_count: int,
) -> int:
    """Compute data completeness percentage (0-100) across the acquisition lifecycle."""
    pts = 0
    if company.domain_verification_status == "verified":
        pts += 15
    elif company.website and company.domain and not company.domain.endswith(".local"):
        pts += 8
    if company.insurance_category and company.insurance_category != "other":
        pts += 10
    if company.location:
        pts += 5
    if company.research_status == "completed":
        pts += 15
    if evidence_count >= 1:
        pts += 10
    if direct_count >= 1:
        pts += 15
    if job_count >= 1:
        pts += 15
    if contact_count >= 1:
        pts += 8
    if verified_contact_count >= 1:
        pts += 7
    return min(100, pts)


async def evaluate_company_qualification(
    db: AsyncSession,
    team_id: uuid.UUID,
    company_id: uuid.UUID,
    thresholds: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """Evaluate account qualification independently from research fit & contact relevance."""
    cfg = {**DEFAULT_QUALIFICATION_THRESHOLDS, **(thresholds or {})}
    company = (
        await db.execute(
            select(Company).where(Company.id == company_id, Company.team_id == team_id)
        )
    ).scalar_one()

    evidences = list(
        (
            await db.execute(
                select(Evidence).where(Evidence.company_id == company_id, Evidence.team_id == team_id)
            )
        ).scalars().all()
    )
    signals = list(
        (
            await db.execute(
                select(OperationalSignal).where(
                    OperationalSignal.company_id == company_id, OperationalSignal.team_id == team_id
                )
            )
        ).scalars().all()
    )
    job_count = (
        await db.execute(
            select(func.count(JobPosting.id)).where(
                JobPosting.company_id == company_id, JobPosting.team_id == team_id, JobPosting.is_active.is_(True)
            )
        )
    ).scalar() or 0
    duty_count = (
        await db.execute(
            select(func.count(JobResponsibility.id)).where(
                JobResponsibility.company_id == company_id,
                JobResponsibility.team_id == team_id,
                JobResponsibility.review_status != "rejected",
            )
        )
    ).scalar() or 0
    intent_signals = list(
        (
            await db.execute(
                select(BuyingIntentSignal).where(
                    BuyingIntentSignal.company_id == company_id, BuyingIntentSignal.team_id == team_id
                )
            )
        ).scalars().all()
    )
    contacts = list(
        (
            await db.execute(
                select(Contact).where(
                    Contact.company_id == company_id,
                    Contact.team_id == team_id,
                    Contact.is_deleted.is_(False),
                )
            )
        ).scalars().all()
    )

    direct_count = sum(1 for e in evidences if e.evidence_level == "DIRECT" and not e.is_contradictory)
    indirect_count = sum(1 for e in evidences if e.evidence_level == "INDIRECT" and not e.is_contradictory)
    contra_count = sum(1 for e in evidences if e.is_contradictory)
    verified_contacts = sum(1 for c in contacts if c.verification_status in {"source_verified", "user_verified"})

    research_fit = company.research_score or 0
    intent_score = compute_buying_intent_score(intent_signals)
    completeness = compute_research_completeness(
        company, len(evidences), direct_count, job_count, len(contacts), verified_contacts
    )

    # Account fit score requires actual evidence — industry/size alone CANNOT produce high fit
    account_fit = 0
    if direct_count > 0 or duty_count > 0:
        account_fit += min(45, research_fit // 2 + direct_count * 8 + min(duty_count, 5) * 4)
        account_fit += min(25, len(signals) * 6)
        if company.insurance_category in {"pc_carrier", "mga", "tpa", "insurance_brokerage", "claims_management"}:
            account_fit += 15
        if company.domain_verification_status == "verified":
            account_fit += 10
        if contra_count > 0:
            account_fit -= min(20, contra_count * 8)
    elif indirect_count > 0 or research_fit > 0:
        # Capped when no DIRECT evidence exists
        account_fit = min(44, int(round(research_fit * 0.55)) + min(indirect_count, 4) * 5)
    else:
        account_fit = 0

    account_fit = max(0, min(100, account_fit))

    missing: List[str] = []
    if company.domain_verification_status != "verified":
        missing.append("Verified official company domain")
    if direct_count == 0:
        missing.append("Direct operational workflow evidence")
    if job_count == 0:
        missing.append("Operational job postings")
    if not contacts:
        missing.append("Decision-maker contact")
    elif verified_contacts == 0:
        missing.append("Verified contact information")
    if not intent_signals:
        missing.append("Current buying-intent signals")

    if company.relevance_classification == "not_relevant":
        tier = "disqualified"
        decision = "disqualified"
        reason = f"Disqualified: marked not relevant ({company.relevance_reason or 'outside target insurance workflows'})."
        next_action = "No further outreach; keep record for audit trail."
    elif direct_count == 0 and indirect_count == 0 and job_count == 0:
        tier = "research_needed"
        decision = "research_needed"
        reason = (
            "Insufficient operational evidence to qualify. Company size or insurance category alone "
            "does not establish repetitive manual workflow need."
        )
        next_action = "Run website research and ingest public job postings."
    elif account_fit >= cfg["tier_1_fit_min"] and (intent_score >= cfg["tier_1_intent_min"] or direct_count >= 2):
        tier = "tier_1"
        decision = "prioritize"
        reason = (
            f"Prioritize: account fit {account_fit}/100 backed by {direct_count} direct evidence item(s), "
            f"{duty_count} extracted job duty excerpt(s), and buying intent {intent_score}/100."
        )
        next_action = "Discover & verify ops/claims decision-maker and draft personalized outreach." if not contacts else "Generate evidence-backed outreach draft for human approval."
    elif account_fit >= cfg["tier_2_fit_min"]:
        tier = "tier_2"
        decision = "validate"
        reason = (
            f"Promising fit ({account_fit}/100) with {direct_count} direct and {indirect_count} indirect finding(s), "
            f"buying intent {intent_score}/100. Additional validation recommended before high-touch outreach."
        )
        next_action = f"Address missing evidence: {missing[0]}." if missing else "Draft cautious exploratory outreach."
    elif account_fit >= cfg["tier_3_fit_min"]:
        tier = "tier_3"
        decision = "monitor"
        reason = (
            f"Weak/indirect evidence ({account_fit}/100 fit, {intent_score}/100 intent). Keep in nurture/monitoring."
        )
        next_action = "Monitor for new job postings or operational transformation announcements."
    else:
        tier = "research_needed"
        decision = "research_needed"
        reason = f"Low verified evidence score ({account_fit}/100). More public research is required."
        next_action = "Add official website, run crawl, or paste relevant job postings."

    # Persist onto company record (unless manually overridden? We keep manual status explicit via override endpoint)
    company.account_fit_score = account_fit
    company.buying_intent_score = intent_score
    company.priority_tier = tier
    company.qualification_decision = decision
    company.qualification_reason = reason
    company.next_recommended_action = next_action
    company.research_completeness_pct = completeness
    if tier in {"tier_1", "tier_2"}:
        company.qualification_status = "qualified"
    elif tier == "disqualified":
        company.qualification_status = "disqualified"
    else:
        company.qualification_status = "needs_research"

    # Sync lead priority if lead exists and not manually overridden
    lead = (
        await db.execute(select(Lead).where(Lead.company_id == company_id, Lead.team_id == team_id))
    ).scalar_one_or_none()
    if lead and not lead.is_manual_override:
        lead.priority = "high" if tier == "tier_1" else ("medium" if tier == "tier_2" else "low")
        if tier in {"tier_1", "tier_2"} and lead.pipeline_stage in {"discovered", "research_completed"}:
            lead.pipeline_stage = "qualified"

    await db.flush()
    return {
        "company_id": str(company.id),
        "company_name": company.name,
        "account_fit_score": account_fit,
        "buying_intent_score": intent_score,
        "research_fit_score": company.research_score,
        "research_completeness_pct": completeness,
        "priority_tier": tier,
        "qualification_decision": decision,
        "qualification_reason": reason,
        "next_recommended_action": next_action,
        "missing_information": missing,
        "evidence_summary": {
            "direct": direct_count,
            "indirect": indirect_count,
            "contradictory": contra_count,
            "job_postings": job_count,
            "job_duties": duty_count,
            "intent_signals": len(intent_signals),
            "contacts": len(contacts),
            "verified_contacts": verified_contacts,
        },
    }
