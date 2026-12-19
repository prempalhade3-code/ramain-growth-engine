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


def compute_relevance_rationale(
    job_title: str,
    industry: str = "",
    signals: Optional[List[OperationalSignal]] = None,
) -> tuple[str, Optional[str]]:
    """Explain why a contact is relevant to detected workflows (never assume senior title alone = buyer)."""
    low = (job_title or "").lower()
    signal_cats = {s.signal_category for s in (signals or [])}
    ind_low = (industry or "").lower()

    if any(k in low for k in ("claims", "head of claims", "vp claims")):
        if "document_heavy_processes" in signal_cats or "insurance" in ind_low:
            return (
                "Direct owner of claims intake/processing queues aligned with document & portal automation.",
                "Claims processing & intake automation",
            )
        return (
            "Claims leadership role; verify claims handling involves repetitive multi-system workflows.",
            "Claims operations",
        )
    if any(k in low for k in ("underwriting", "policy admin")):
        return (
            "Owns submission intake, loss-run handling, and broker-to-carrier portal workflows.",
            "Underwriting submission & policy admin",
        )
    if any(k in low for k in ("accounts payable", "ap ", "controller", "finance")):
        if "document_heavy_processes" in signal_cats or "repetitive_manual_workflows" in signal_cats:
            return (
                "Finance/AP owner linked to detected invoice, reconciliation, or document-heavy signals.",
                "Supplier invoice & AP reconciliation",
            )
        return (
            "Finance leader; confirm manual AP/reconciliation volume before treating as primary buyer.",
            "Finance & AP operations",
        )
    if any(k in low for k in ("automation", "transformation", "rpa", "process excellence")):
        return (
            "Direct mandate to automate repetitive back-office operations without replacing legacy systems.",
            "Cross-system UI automation",
        )
    if any(k in low for k in ("coo", "chief operating", "vp of operations", "vice president of operations", "head of operations", "director of operations", "business operations", "insurance operations", "loan operations", "commercial operations", "revenue cycle")):
        if signal_cats:
            cats = ", ".join(sorted(signal_cats)).replace("_", " ")
            return (
                f"Operations owner directly impacted by detected public signal(s): {cats}.",
                "Core operational workflow automation",
            )
        return (
            "Operations executive in target ICP industry; operational pain point not yet verified publicly.",
            "General operations (unverified signal)",
        )
    if any(k in low for k in ("cio", "chief information", "cto", "chief technology")):
        return (
            "Technical evaluator for UI/computer-use agents operating legacy software safely alongside existing IT.",
            "Legacy system interoperability",
        )
    if any(k in low for k in ("ceo", "chief executive", "founder")):
        return (
            "Executive sponsor for mid-market firms, not always the day-to-day workflow owner—pair with Ops/Claims/AP lead.",
            "Executive sponsorship",
        )
    return (
        "Title does not directly map to core operations, claims, underwriting, AP, or automation buying authority.",
        None,
    )


def infer_department_and_seniority(job_title: str) -> tuple[str, str]:
    """Infer operational department and seniority tier from job title."""
    low = (job_title or "").lower()
    if any(k in low for k in ("claims", "fnol", "loss run")):
        dept = "Claims Operations"
    elif any(k in low for k in ("underwriting", "policy admin", "submission")):
        dept = "Underwriting Operations"
    elif any(k in low for k in ("automation", "rpa", "digital transformation", "process improvement", "process excellence")):
        dept = "Automation & Transformation"
    elif any(k in low for k in ("accounts payable", "finance", "cfo", "controller", "billing", "shared services")):
        dept = "Finance & Shared Services"
    elif any(k in low for k in ("cio", "cto", "technology", "information systems", "enterprise app", "it ")):
        dept = "Technology & IT"
    elif any(k in low for k in ("operations", "coo", "operating officer", "business operations")):
        dept = "Operations"
    elif any(k in low for k in ("ceo", "founder", "president", "managing director")):
        dept = "Executive"
    else:
        dept = "Other"

    if any(k in low for k in ("chief ", "coo", "cio", "cto", "cfo", "ceo", "cdo", "founder", "president")):
        sen = "c_level"
    elif any(k in low for k in ("svp", "evp", "senior vice president")):
        sen = "svp"
    elif any(k in low for k in ("vp", "vice president", "head of")):
        sen = "vp_head"
    elif "director" in low:
        sen = "director"
    elif "manager" in low or "lead" in low:
        sen = "manager"
    else:
        sen = "individual"
    return dept, sen


def score_contact_relevance(
    job_title: str,
    department: Optional[str] = None,
    seniority: Optional[str] = None,
    verification_status: str = "unverified",
    email: Optional[str] = None,
    signals: Optional[List[OperationalSignal]] = None,
    industry: str = "",
) -> tuple[int, Dict[str, int]]:
    """Score contact relevance (0-100) independently from company fit.

    A Director of Claims Ops outranks a CEO when the identified problem is in Claims Ops.
    """
    inferred_dept, inferred_sen = infer_department_and_seniority(job_title)
    dept = department or inferred_dept
    sen = seniority if seniority and seniority != "unknown" else inferred_sen

    dept_scores = {
        "Claims Operations": 28,
        "Underwriting Operations": 26,
        "Automation & Transformation": 28,
        "Operations": 24,
        "Finance & Shared Services": 20,
        "Technology & IT": 18,
        "Executive": 14,
        "Other": 5,
    }
    dept_pts = dept_scores.get(dept, 5)

    # Workflow alignment bonus
    sig_text = " ".join(f"{s.signal_category} {s.workflow_name or ''} {s.possible_problem}" for s in (signals or [])).lower()
    low_title = (job_title or "").lower()
    wf_pts = 8
    if "claim" in sig_text and "claim" in low_title:
        wf_pts = 22
    elif "underwrit" in sig_text and "underwrit" in low_title:
        wf_pts = 22
    elif any(k in sig_text for k in ("invoice", "billing", "reconcil")) and any(k in low_title for k in ("finance", "ap", "controller", "billing")):
        wf_pts = 20
    elif any(k in low_title for k in ("automation", "transformation", "operations")) and signals:
        wf_pts = 18

    # Decision authority & seniority
    sen_pts = {"vp_head": 18, "director": 17, "svp": 16, "c_level": 14, "manager": 12, "individual": 4}.get(sen, 8)
    title_pts = 14 if any(k in low_title for k in ("claims", "underwriting", "automation", "operations", "transformation", "ap", "controller")) else 7

    # Data confidence
    data_pts = 0
    if verification_status in {"user_verified", "source_verified"}:
        data_pts += 12
    if email:
        data_pts += 6

    breakdown = {
        "department_relevance": dept_pts,
        "workflow_alignment": wf_pts,
        "seniority_authority": sen_pts,
        "job_title_relevance": title_pts,
        "data_confidence": data_pts,
    }
    return min(100, sum(breakdown.values())), breakdown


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
    relevance_rationale: Optional[str] = None,
    associated_workflow: Optional[str] = None,
    apollo_person_id: Optional[str] = None,
    actor_user_id: Optional[uuid.UUID] = None,
) -> Contact:
    """Create a contact if not duplicate (by email or name+title) and update lead score."""
    clean_name = full_name.strip()
    clean_title = job_title.strip()
    clean_email = email.strip().lower() if email else None

    if not relevance_rationale or not associated_workflow:
        comp = (
            await db.execute(select(Company).where(Company.id == company_id, Company.team_id == team_id))
        ).scalar_one_or_none()
        sigs = (
            await db.execute(
                select(OperationalSignal).where(
                    OperationalSignal.company_id == company_id,
                    OperationalSignal.team_id == team_id,
                )
            )
        ).scalars().all()
        computed_rationale, computed_wf = compute_relevance_rationale(
            clean_title,
            industry=comp.industry if comp else "",
            signals=list(sigs),
        )
        relevance_rationale = relevance_rationale or computed_rationale
        associated_workflow = associated_workflow or computed_wf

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

    dept, sen = infer_department_and_seniority(clean_title)
    sigs_for_score = list(
        (
            await db.execute(
                select(OperationalSignal).where(
                    OperationalSignal.company_id == company_id,
                    OperationalSignal.team_id == team_id,
                )
            )
        ).scalars().all()
    )
    rel_score, rel_breakdown = score_contact_relevance(
        job_title=clean_title,
        department=dept,
        seniority=sen,
        verification_status=verification_status,
        email=clean_email,
        signals=sigs_for_score,
    )
    status_val = "verified" if verification_status in {"source_verified", "user_verified"} else "needs_verification"
    conf_val = "high" if verification_status in {"source_verified", "user_verified"} else ("medium" if clean_email else "low")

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
        relevance_rationale=relevance_rationale,
        associated_workflow=associated_workflow,
        department=dept,
        seniority=sen,
        source_url=public_profile_url,
        discovery_method=data_source,
        contact_status=status_val,
        confidence_level=conf_val,
        relevance_score=rel_score,
        relevance_breakdown=rel_breakdown,
        last_verified_at=datetime.now(timezone.utc) if status_val == "verified" else None,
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
