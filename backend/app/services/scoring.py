"""Explainable Lead Qualification & Scoring Engine with deduplicated signals and audit history."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import ScoringConfig
from app.models.company import Company, Evidence, OperationalSignal
from app.models.crm import Contact, Lead, LeadScore
from app.models.system import AuditLog, Notification

INDUSTRY_RELEVANCE_RATIOS: Dict[str, float] = {
    "insurance": 1.0,
    "financial services": 0.88,
    "mortgage": 0.9,
    "pharma": 0.78,
    "healthcare": 0.78,
    "enterprise operations": 0.65,
    "logistics": 0.65,
    "procurement": 0.7,
}

RELEVANT_BUYER_TERMS = (
    "coo", "chief operating", "cio", "chief information", "cto", "chief technology",
    "ceo", "chief executive", "founder", "vp of operations", "vice president of operations",
    "head of operations", "director of operations", "insurance operations", "underwriting",
    "claims", "vp of finance", "accounts payable", "controller", "automation",
    "transformation", "revenue cycle", "loan operations", "commercial operations",
)


def compute_priority(
    score: int,
    cfg: ScoringConfig,
    *,
    is_disqualified: bool = False,
    strong_negative: bool = False,
) -> str:
    """Classify lead priority into high / medium / low / unqualified.

    Weight model rationale (sum = 100):
    - Repetitive manual workflows (30): primary buying trigger for RamAIn UI agents.
    - Multiple software systems / portals (20): strongest moat over pure API tools.
    - Relevant operational hiring (15): confirms manual queue scaling in public job data.
    - Industry relevance (15): weights ICP operational density without qualifying alone.
    - Potential workflow volume (10): prioritizes repeatable ROI scale.
    - Relevant decision-maker identified (10): readiness signal only; cannot qualify alone.
    """
    if is_disqualified or strong_negative:
        return "unqualified"
    if score >= cfg.high_priority_threshold:
        return "high"
    if score >= cfg.medium_priority_threshold:
        return "medium"
    return "low"


def _industry_ratio(industry: str) -> float:
    low = (industry or "").lower()
    for key, ratio in INDUSTRY_RELEVANCE_RATIOS.items():
        if key in low:
            return ratio
    return 0.25


def _is_relevant_buyer_title(title: str) -> bool:
    low = (title or "").lower()
    return any(term in low for term in RELEVANT_BUYER_TERMS)


async def recalculate_lead_score(
    db: AsyncSession,
    team_id: uuid.UUID,
    company_id: uuid.UUID,
    actor_user_id: Optional[uuid.UUID] = None,
    force_override_reset: bool = False,
) -> Lead:
    """Compute explainable score from distinct observed evidence, signals, industry, and verified buyers."""
    cfg_res = await db.execute(select(ScoringConfig).where(ScoringConfig.team_id == team_id))
    cfg = cfg_res.scalar_one_or_none()
    if cfg is None:
        cfg = ScoringConfig(team_id=team_id)
        db.add(cfg)
        await db.flush()

    company_res = await db.execute(
        select(Company).where(Company.id == company_id, Company.team_id == team_id)
    )
    company = company_res.scalar_one()

    lead_res = await db.execute(
        select(Lead).where(Lead.company_id == company_id, Lead.team_id == team_id)
    )
    lead = lead_res.scalar_one_or_none()
    if lead is None:
        lead = Lead(team_id=team_id, company_id=company_id, pipeline_stage="discovered")
        db.add(lead)
        await db.flush()

    sig_res = await db.execute(
        select(OperationalSignal).where(
            OperationalSignal.company_id == company_id,
            OperationalSignal.team_id == team_id,
        )
    )
    signals = list(sig_res.scalars().all())

    ev_res = await db.execute(
        select(Evidence).where(Evidence.company_id == company_id, Evidence.team_id == team_id)
    )
    evidence_items = list(ev_res.scalars().all())

    contact_res = await db.execute(
        select(Contact).where(
            Contact.company_id == company_id,
            Contact.team_id == team_id,
            Contact.is_deleted.is_(False),
        )
    )
    contacts = list(contact_res.scalars().all())

    # Deduplicate counted evidence IDs per dimension so re-runs cannot inflate scores
    categories = {s.signal_category for s in signals}
    missing_evidence: List[str] = []

    def distinct_evidence_count(target_cats: set[str]) -> int:
        keys = set()
        for s in signals:
            if s.signal_category in target_cats:
                keys.add(str(s.evidence_id or s.id))
        return len(keys)

    # 1. Repetitive manual workflows (default 30)
    rep_distinct = distinct_evidence_count({"repetitive_manual_workflows", "document_heavy_processes"})
    has_explicit_manual = any(s.signal_category == "repetitive_manual_workflows" for s in signals)
    if rep_distinct >= 2 and has_explicit_manual:
        rep_pts = cfg.weight_repetitive_workflows
        rep_reason = f"Observed {rep_distinct} distinct evidence excerpts of repetitive manual/document workflows."
    elif rep_distinct >= 1 and has_explicit_manual:
        rep_pts = round(cfg.weight_repetitive_workflows * 0.75)
        rep_reason = f"Observed 1 distinct excerpt mentioning manual/repetitive work."
    elif rep_distinct >= 1:
        # Document-heavy terminology alone (without explicit manual work phrasing) gets conservative credit
        rep_pts = round(cfg.weight_repetitive_workflows * 0.5)
        rep_reason = f"Observed {rep_distinct} document-heavy workflow excerpt(s); manual effort unconfirmed."
        missing_evidence.append("Direct confirmation that document processing involves manual data entry")
    else:
        rep_pts = 0
        rep_reason = "No direct public evidence of repetitive manual workflows yet."
        missing_evidence.append("Public evidence of repetitive data entry or document-heavy workflows")

    # 2. Multiple software systems or portals (default 20)
    sys_distinct = distinct_evidence_count({"multiple_systems_portals"})
    if sys_distinct >= 2:
        sys_pts = cfg.weight_multiple_systems
        sys_reason = f"Observed {sys_distinct} distinct references to multiple portals or legacy software."
    elif sys_distinct == 1:
        sys_pts = round(cfg.weight_multiple_systems * 0.75)
        sys_reason = "Observed 1 distinct reference to portal or multi-system operations."
    else:
        sys_pts = 0
        sys_reason = "No public evidence of multiple portals or legacy systems found."
        missing_evidence.append("Confirmation of multiple portals, carrier/ERP systems, or legacy UI workflows")

    # 3. Relevant operational hiring (default 15)
    hire_distinct = distinct_evidence_count({"operational_hiring"})
    if hire_distinct >= 1:
        hire_pts = cfg.weight_operational_hiring
        hire_reason = f"Observed {hire_distinct} distinct operational hiring signal(s) on public pages."
    else:
        hire_pts = 0
        hire_reason = "No repetitive operational job postings observed yet."
        missing_evidence.append("Public careers/job listings for operations, claims, AP, or data entry roles")

    # 4. Industry relevance (default 15)
    ind_ratio = _industry_ratio(company.industry)
    ind_pts = round(cfg.weight_industry_relevance * ind_ratio)
    ind_reason = f"Industry '{company.industry}' scored at {round(ind_ratio * 100)}% ICP fit."

    # 5. Potential workflow volume (default 10)
    vol_distinct = distinct_evidence_count({"high_volume_operations"})
    if vol_distinct >= 1:
        vol_pts = cfg.weight_workflow_volume
        vol_reason = "Public evidence references high-volume operational queues."
    elif company.employee_count and company.employee_count >= 100:
        vol_pts = round(cfg.weight_workflow_volume * 0.6)
        vol_reason = f"Company size ({company.employee_count} employees) suggests meaningful operational volume."
    elif len(evidence_items) >= 3:
        vol_pts = round(cfg.weight_workflow_volume * 0.3)
        vol_reason = "Multiple operational excerpts found; explicit volume metrics unconfirmed."
        missing_evidence.append("Explicit transaction, claim, loan, or invoice volume metrics")
    else:
        vol_pts = 0
        vol_reason = "Insufficient volume indicators observed."
        missing_evidence.append("Transaction, claims, invoice, or headcount scale evidence")

    # 6. Relevant decision-maker identified (default 10)
    relevant_contacts = [c for c in contacts if _is_relevant_buyer_title(c.job_title)]
    verified_relevant = [
        c for c in relevant_contacts if c.verification_status in {"source_verified", "user_verified"}
    ]
    if verified_relevant:
        primary = next((c for c in verified_relevant if c.relevance == "primary"), verified_relevant[0])
        dm_pts = cfg.weight_decision_maker
        dm_reason = f"Verified relevant decision-maker: {primary.full_name} ({primary.job_title})."
    elif relevant_contacts:
        primary = relevant_contacts[0]
        dm_pts = round(cfg.weight_decision_maker * 0.6)
        dm_reason = f"Relevant title found but unverified: {primary.full_name} ({primary.job_title})."
        missing_evidence.append("Verify decision-maker contact details/source before outreach")
    elif contacts:
        dm_pts = round(cfg.weight_decision_maker * 0.2)
        dm_reason = f"Contact stored ({contacts[0].job_title}), but title is not a primary operations/finance buyer."
        missing_evidence.append("Identify a relevant COO, VP Ops, Head of Underwriting/AP, or CIO/CTO")
    else:
        dm_pts = 0
        dm_reason = "No relevant decision-maker identified yet."
        missing_evidence.append("Identified operational or finance decision-maker contact")

    # Apply transparent penalties from deduplicated negative evidence (already automated, competitor, API-first)
    neg_items: List[Dict[str, Any]] = list(lead.negative_evidence or [])
    seen_neg_cats: set[str] = set()
    neg_penalty = 0
    has_competitor_signal = False
    for neg in neg_items:
        cat = str(neg.get("category") or neg.get("phrase") or "")
        if not cat or cat in seen_neg_cats:
            continue
        seen_neg_cats.add(cat)
        neg_penalty += int(neg.get("penalty", 15))
        if cat == "competitor_or_vendor":
            has_competitor_signal = True

    raw_total = min(100, rep_pts + sys_pts + hire_pts + ind_pts + vol_pts + dm_pts)
    total_score = max(0, raw_total - neg_penalty)
    # Prevent industry + contact alone (zero operational evidence) from qualifying as medium/high
    has_operational_evidence = bool(rep_pts or sys_pts or hire_pts)
    if not has_operational_evidence:
        total_score = min(total_score, max(0, cfg.medium_priority_threshold - 1))

    is_disqualified = lead.pipeline_stage == "disqualified"
    strong_negative = has_competitor_signal or neg_penalty >= 25
    priority = compute_priority(
        total_score,
        cfg,
        is_disqualified=is_disqualified,
        strong_negative=strong_negative,
    )

    breakdown: Dict[str, Any] = {
        "repetitive_workflows": {"points": rep_pts, "max": cfg.weight_repetitive_workflows, "reason": rep_reason},
        "multiple_systems": {"points": sys_pts, "max": cfg.weight_multiple_systems, "reason": sys_reason},
        "operational_hiring": {"points": hire_pts, "max": cfg.weight_operational_hiring, "reason": hire_reason},
        "industry_relevance": {"points": ind_pts, "max": cfg.weight_industry_relevance, "reason": ind_reason},
        "workflow_volume": {"points": vol_pts, "max": cfg.weight_workflow_volume, "reason": vol_reason},
        "decision_maker": {"points": dm_pts, "max": cfg.weight_decision_maker, "reason": dm_reason},
        "negative_evidence": {
            "penalty": -neg_penalty if neg_penalty else 0,
            "count": len(seen_neg_cats),
            "reason": (
                f"Deducted {neg_penalty} pts based on {len(seen_neg_cats)} negative fit indicator(s)."
                if neg_penalty
                else "No negative fit indicators detected."
            ),
        },
        "raw_total_before_penalty": raw_total,
        "signal_categories": sorted(categories),
    }

    now = datetime.now(timezone.utc)
    prev_stage = lead.pipeline_stage

    db.add(
        LeadScore(
            team_id=team_id,
            lead_id=lead.id,
            total_score=total_score,
            priority=priority,
            breakdown=breakdown,
            missing_evidence=missing_evidence,
            is_override=False,
            scored_by=actor_user_id,
            scored_at=now,
        )
    )

    if force_override_reset or not lead.is_manual_override:
        lead.current_score = total_score
        lead.priority = priority
        lead.is_manual_override = False
        lead.override_reason = None

    lead.score_breakdown = breakdown
    lead.missing_evidence = missing_evidence

    if lead.pipeline_stage in {"discovered", "research_pending", "research_completed"} and company.research_status == "completed":
        if strong_negative:
            company.qualification_status = "unqualified"
        elif total_score >= cfg.medium_priority_threshold and has_operational_evidence:
            lead.pipeline_stage = "qualified"
            company.qualification_status = "qualified"
        else:
            lead.pipeline_stage = "research_completed"
            company.qualification_status = "needs_review"

    if contacts and lead.pipeline_stage == "qualified":
        lead.pipeline_stage = "decision_maker_identified"

    if prev_stage != "qualified" and lead.pipeline_stage == "qualified":
        db.add(
            AuditLog(
                team_id=team_id,
                actor_user_id=actor_user_id,
                action="prospect_qualified",
                entity_type="lead",
                entity_id=str(lead.id),
                details={"company_id": str(company.id), "score": lead.current_score, "priority": lead.priority},
            )
        )
        db.add(
            Notification(
                team_id=team_id,
                title="Prospect Qualified",
                message=f"{company.name} scored {lead.current_score} ({lead.priority} priority).",
                category="prospect_qualified",
            )
        )

    await db.flush()
    return lead


async def override_lead_score(
    db: AsyncSession,
    team_id: uuid.UUID,
    lead_id: uuid.UUID,
    new_score: int,
    reason: str,
    actor_user_id: uuid.UUID,
) -> Lead:
    """Apply a human override to a lead's score while preserving full history."""
    cfg_res = await db.execute(select(ScoringConfig).where(ScoringConfig.team_id == team_id))
    cfg = cfg_res.scalar_one_or_none() or ScoringConfig(team_id=team_id)

    lead_res = await db.execute(
        select(Lead).where(Lead.id == lead_id, Lead.team_id == team_id, Lead.is_deleted.is_(False))
    )
    lead = lead_res.scalar_one()

    priority = compute_priority(new_score, cfg)
    now = datetime.now(timezone.utc)

    db.add(
        LeadScore(
            team_id=team_id,
            lead_id=lead.id,
            total_score=new_score,
            priority=priority,
            breakdown=lead.score_breakdown,
            missing_evidence=lead.missing_evidence,
            is_override=True,
            override_reason=reason,
            scored_by=actor_user_id,
            scored_at=now,
        )
    )

    lead.current_score = new_score
    lead.priority = priority
    lead.is_manual_override = True
    lead.override_reason = reason
    await db.flush()
    return lead
