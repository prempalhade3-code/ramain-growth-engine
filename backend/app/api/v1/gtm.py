"""End-to-end GTM lifecycle endpoints: Enrichment, Job Postings, Intent, Qualification, Outreach Send/Versions, Replies, Suppression, Meetings, Deals, Timeline & Funnel Analytics."""

from __future__ import annotations

import csv
import hashlib
import io
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_context
from app.db.session import get_db
from app.integrations.email.adapter import get_email_provider_status, send_authorized_email
from app.models.auth import User
from app.models.company import Company, Evidence, OperationalSignal, ResearchJob
from app.models.crm import Contact, Deal, Lead, Task
from app.models.gtm import (
    BuyingIntentSignal,
    JobPosting,
    JobResponsibility,
    Meeting,
    OutreachVersion,
    Reply,
    SuppressionEntry,
)
from app.models.outreach import OutreachActivity, OutreachDraft
from app.models.system import AuditLog
from app.services.contacts import infer_department_and_seniority, score_contact_relevance
from app.services.job_postings import (
    discover_public_ats_postings,
    fetch_job_text_from_url,
    ingest_job_posting,
)
from app.services.outreach import generate_outreach_draft
from app.services.qualification import (
    DEFAULT_QUALIFICATION_THRESHOLDS,
    evaluate_company_qualification,
)
from app.services.reply_intelligence import classify_reply

router = APIRouter(tags=["GTM Lifecycle"])


class _ScopedUser:
    """Thin adapter exposing id & team_id from AuthContext to keep handlers compact."""
    def __init__(self, ctx: AuthContext):
        self.id = ctx.user.id
        self.team_id = ctx.team.id
        self.role = ctx.role


async def get_current_user(ctx: AuthContext = Depends(get_current_context)) -> _ScopedUser:
    return _ScopedUser(ctx)


User = _ScopedUser


def _hash(*parts: str) -> str:
    return hashlib.sha256("|".join((p or "").strip().lower() for p in parts).encode("utf-8")).hexdigest()


def _audit(
    db: AsyncSession,
    user: User,
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    db.add(
        AuditLog(
            team_id=user.team_id,
            actor_user_id=user.id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details or {},
        )
    )


def _safe_rate(num: int, denom: int) -> Optional[float]:
    if denom <= 0:
        return None
    return round((num / denom) * 100.0, 2)


# ---------------------------------------------------------------------------
# 1. Manual Company Enrichment & Domain Verification
# ---------------------------------------------------------------------------

class CompanyEnrichRequest(BaseModel):
    website: Optional[str] = None
    insurance_category: Optional[str] = None
    location: Optional[str] = None
    description: Optional[str] = None
    parent_company: Optional[str] = None
    subsidiaries: Optional[List[str]] = None
    domain_source: Optional[str] = "manual_operator"
    domain_verification_status: Optional[str] = None  # verified | probable | unverified
    redirect_warning: Optional[str] = None


@router.patch("/companies/{company_id}/enrich")
async def enrich_company_manually(
    company_id: uuid.UUID,
    payload: CompanyEnrichRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    company = (
        await db.execute(
            select(Company).where(
                Company.id == company_id,
                Company.team_id == user.team_id,
                Company.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    changes: Dict[str, Any] = {}
    if payload.website is not None and payload.website.strip():
        clean_url = payload.website.strip()
        if not clean_url.startswith(("http://", "https://")):
            clean_url = f"https://{clean_url}"
        parsed = urlparse(clean_url)
        dom = parsed.netloc.lower().removeprefix("www.")
        if not dom:
            raise HTTPException(status_code=400, detail="Invalid website URL")
        company.website = clean_url
        company.domain = dom
        changes["website"] = clean_url
    if payload.insurance_category is not None:
        company.insurance_category = payload.insurance_category
        changes["insurance_category"] = payload.insurance_category
    if payload.location is not None:
        company.location = payload.location
        changes["location"] = payload.location
    if payload.description is not None:
        company.description = payload.description
        changes["description"] = "updated"
    if payload.parent_company is not None:
        company.parent_company = payload.parent_company
        changes["parent_company"] = payload.parent_company
    if payload.subsidiaries is not None:
        company.subsidiaries = payload.subsidiaries
        changes["subsidiaries"] = payload.subsidiaries
    if payload.domain_source is not None:
        company.domain_source = payload.domain_source
        changes["domain_source"] = payload.domain_source
    if payload.domain_verification_status in {"verified", "probable", "unverified"}:
        company.domain_verification_status = payload.domain_verification_status
        changes["domain_verification_status"] = payload.domain_verification_status
    if payload.redirect_warning is not None:
        company.redirect_warning = payload.redirect_warning
        changes["redirect_warning"] = payload.redirect_warning

    _audit(db, user, "company_enriched_manually", "company", str(company.id), changes)
    await db.commit()
    await db.refresh(company)
    return {
        "id": str(company.id),
        "name": company.name,
        "website": company.website,
        "domain": company.domain,
        "domain_verification_status": company.domain_verification_status,
        "domain_source": company.domain_source,
        "insurance_category": company.insurance_category,
        "location": company.location,
        "parent_company": company.parent_company,
        "subsidiaries": company.subsidiaries,
        "redirect_warning": company.redirect_warning,
    }


# ---------------------------------------------------------------------------
# 2. Job Postings & Operational Duty Extraction
# ---------------------------------------------------------------------------

class JobPostingCreateRequest(BaseModel):
    company_id: uuid.UUID
    title: str = Field(..., min_length=2, max_length=300)
    department: Optional[str] = None
    location: Optional[str] = None
    posting_url: Optional[str] = None
    raw_description: Optional[str] = None
    published_at: Optional[str] = None
    ats_provider: str = "manual"


class JobDiscoverRequest(BaseModel):
    ats_provider: Optional[str] = None
    board_slug: Optional[str] = None
    max_postings: int = Field(default=15, ge=1, le=50)


class ReviewStatusRequest(BaseModel):
    review_status: str = Field(..., pattern="^(pending_review|approved|rejected)$")


def _serialize_posting(p: JobPosting, duties: List[JobResponsibility]) -> Dict[str, Any]:
    return {
        "id": str(p.id),
        "company_id": str(p.company_id),
        "title": p.title,
        "department": p.department,
        "location": p.location,
        "posting_url": p.posting_url,
        "ats_provider": p.ats_provider,
        "external_job_id": p.external_job_id,
        "published_at": p.published_at,
        "retrieved_at": p.retrieved_at.isoformat() if p.retrieved_at else None,
        "raw_description": p.raw_description,
        "is_active": p.is_active,
        "review_status": p.review_status,
        "responsibilities": [
            {
                "id": str(d.id),
                "quoted_passage": d.quoted_passage,
                "workflow_category": d.workflow_category,
                "action_performed": d.action_performed,
                "system_mentioned": d.system_mentioned,
                "evidence_level": d.evidence_level,
                "confidence_level": d.confidence_level,
                "relevance_explanation": d.relevance_explanation,
                "review_status": d.review_status,
                "evidence_id": str(d.evidence_id) if d.evidence_id else None,
            }
            for d in duties
        ],
    }


@router.get("/job-postings")
async def list_job_postings(
    company_id: Optional[uuid.UUID] = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(JobPosting).where(JobPosting.team_id == user.team_id)
    if company_id:
        stmt = stmt.where(JobPosting.company_id == company_id)
    postings = list((await db.execute(stmt.order_by(JobPosting.retrieved_at.desc()))).scalars().all())
    if not postings:
        return []
    ids = [p.id for p in postings]
    duties = list(
        (
            await db.execute(
                select(JobResponsibility).where(
                    JobResponsibility.team_id == user.team_id,
                    JobResponsibility.job_posting_id.in_(ids),
                )
            )
        ).scalars().all()
    )
    by_post: Dict[uuid.UUID, List[JobResponsibility]] = {}
    for d in duties:
        by_post.setdefault(d.job_posting_id, []).append(d)
    return [_serialize_posting(p, by_post.get(p.id, [])) for p in postings]


@router.post("/job-postings", status_code=201)
async def create_job_posting(
    payload: JobPostingCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    company = (
        await db.execute(
            select(Company).where(Company.id == payload.company_id, Company.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    raw_desc = (payload.raw_description or "").strip()
    title = payload.title.strip()
    if not raw_desc and payload.posting_url:
        fetched_title, fetched_text, err = await fetch_job_text_from_url(payload.posting_url)
        if err or not fetched_text:
            raise HTTPException(status_code=400, detail=err or "Could not extract text from URL")
        raw_desc = fetched_text
        if not title and fetched_title:
            title = fetched_title
    if not raw_desc:
        raise HTTPException(status_code=400, detail="Provide either raw_description or a fetchable posting_url")

    posting, resps, is_new = await ingest_job_posting(
        db=db,
        team_id=user.team_id,
        company_id=company.id,
        title=title,
        raw_description=raw_desc,
        posting_url=payload.posting_url,
        department=payload.department,
        location=payload.location,
        ats_provider=payload.ats_provider,
        published_at=payload.published_at,
    )
    _audit(
        db, user, "job_posting_ingested", "job_posting", str(posting.id),
        {"company_id": str(company.id), "is_new": is_new, "duties_extracted": len(resps)},
    )
    await db.commit()
    return {**_serialize_posting(posting, resps), "is_new": is_new}


@router.post("/job-postings/companies/{company_id}/discover")
async def discover_company_ats(
    company_id: uuid.UUID,
    payload: JobDiscoverRequest = JobDiscoverRequest(),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    company = (
        await db.execute(
            select(Company).where(Company.id == company_id, Company.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    result = await discover_public_ats_postings(
        db=db,
        team_id=user.team_id,
        company=company,
        ats_provider=payload.ats_provider,
        board_slug=payload.board_slug,
        max_postings=payload.max_postings,
    )
    _audit(db, user, "job_postings_ats_discovered", "company", str(company.id), result)
    await db.commit()
    return result


@router.patch("/job-postings/{posting_id}/review")
async def review_job_posting(
    posting_id: uuid.UUID,
    payload: ReviewStatusRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    posting = (
        await db.execute(
            select(JobPosting).where(JobPosting.id == posting_id, JobPosting.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not posting:
        raise HTTPException(status_code=404, detail="Job posting not found")
    posting.review_status = payload.review_status
    _audit(db, user, "job_posting_reviewed", "job_posting", str(posting.id), {"status": payload.review_status})
    await db.commit()
    return {"id": str(posting.id), "review_status": posting.review_status}


@router.patch("/job-postings/responsibilities/{responsibility_id}/review")
async def review_job_responsibility(
    responsibility_id: uuid.UUID,
    payload: ReviewStatusRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    resp = (
        await db.execute(
            select(JobResponsibility).where(
                JobResponsibility.id == responsibility_id,
                JobResponsibility.team_id == user.team_id,
            )
        )
    ).scalar_one_or_none()
    if not resp:
        raise HTTPException(status_code=404, detail="Job responsibility not found")
    resp.review_status = payload.review_status
    if resp.evidence_id:
        ev = (
            await db.execute(
                select(Evidence).where(Evidence.id == resp.evidence_id, Evidence.team_id == user.team_id)
            )
        ).scalar_one_or_none()
        if ev:
            ev.verification_status = "verified" if payload.review_status == "approved" else (
                "rejected" if payload.review_status == "rejected" else "observed"
            )
    _audit(db, user, "job_responsibility_reviewed", "job_responsibility", str(resp.id), {"status": payload.review_status})
    await db.commit()
    return {"id": str(resp.id), "review_status": resp.review_status}


# ---------------------------------------------------------------------------
# 3. Buying-Intent Signals
# ---------------------------------------------------------------------------

class IntentSignalCreateRequest(BaseModel):
    company_id: uuid.UUID
    signal_type: str
    supporting_excerpt: str = Field(..., min_length=10)
    source_url: Optional[str] = None
    published_at: Optional[str] = None
    strength: str = Field(default="medium", pattern="^(weak|medium|strong)$")
    confidence_level: str = Field(default="medium", pattern="^(low|medium|high)$")
    is_current: bool = True
    is_relevant_to_ramain: bool = True
    notes: Optional[str] = None


@router.get("/intent-signals")
async def list_intent_signals(
    company_id: Optional[uuid.UUID] = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(BuyingIntentSignal).where(BuyingIntentSignal.team_id == user.team_id)
    if company_id:
        stmt = stmt.where(BuyingIntentSignal.company_id == company_id)
    rows = list((await db.execute(stmt.order_by(BuyingIntentSignal.discovered_at.desc()))).scalars().all())
    return [
        {
            "id": str(r.id),
            "company_id": str(r.company_id),
            "signal_type": r.signal_type,
            "source_url": r.source_url,
            "supporting_excerpt": r.supporting_excerpt,
            "published_at": r.published_at,
            "discovered_at": r.discovered_at.isoformat(),
            "strength": r.strength,
            "confidence_level": r.confidence_level,
            "is_current": r.is_current,
            "is_relevant_to_ramain": r.is_relevant_to_ramain,
            "notes": r.notes,
        }
        for r in rows
    ]


@router.post("/intent-signals", status_code=201)
async def create_intent_signal(
    payload: IntentSignalCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    company = (
        await db.execute(
            select(Company).where(Company.id == payload.company_id, Company.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    ch = _hash(payload.signal_type, payload.supporting_excerpt[:160], payload.source_url or "")
    existing = (
        await db.execute(
            select(BuyingIntentSignal).where(
                BuyingIntentSignal.team_id == user.team_id,
                BuyingIntentSignal.company_id == company.id,
                BuyingIntentSignal.content_hash == ch,
            )
        )
    ).scalar_one_or_none()
    if existing:
        return {"id": str(existing.id), "duplicate": True}

    sig = BuyingIntentSignal(
        team_id=user.team_id,
        company_id=company.id,
        signal_type=payload.signal_type,
        source_url=payload.source_url,
        supporting_excerpt=payload.supporting_excerpt,
        published_at=payload.published_at,
        discovered_at=datetime.now(timezone.utc),
        strength=payload.strength,
        confidence_level=payload.confidence_level,
        is_current=payload.is_current,
        is_relevant_to_ramain=payload.is_relevant_to_ramain,
        notes=payload.notes,
        content_hash=ch,
    )
    db.add(sig)
    await db.flush()
    _audit(db, user, "buying_intent_signal_added", "buying_intent_signal", str(sig.id))
    await db.commit()
    return {"id": str(sig.id), "duplicate": False, "signal_type": sig.signal_type, "strength": sig.strength}


# ---------------------------------------------------------------------------
# 4. Separate Prospect Qualification Engine
# ---------------------------------------------------------------------------

class QualificationOverrideRequest(BaseModel):
    priority_tier: str = Field(..., pattern="^(tier_1|tier_2|tier_3|research_needed|disqualified)$")
    reason: str = Field(..., min_length=5)


@router.get("/qualification/prospects")
async def list_qualified_prospects(
    tier: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Company).where(Company.team_id == user.team_id, Company.is_deleted.is_(False))
    if tier:
        stmt = stmt.where(Company.priority_tier == tier)
    companies = list(
        (
            await db.execute(
                stmt.order_by(Company.account_fit_score.desc().nullslast(), Company.buying_intent_score.desc().nullslast())
            )
        ).scalars().all()
    )
    return [
        {
            "id": str(c.id),
            "name": c.name,
            "domain": c.domain,
            "insurance_category": c.insurance_category,
            "domain_verification_status": c.domain_verification_status,
            "research_score": c.research_score,
            "account_fit_score": c.account_fit_score,
            "buying_intent_score": c.buying_intent_score,
            "research_completeness_pct": c.research_completeness_pct,
            "priority_tier": c.priority_tier or "research_needed",
            "qualification_decision": c.qualification_decision or "research_needed",
            "qualification_reason": c.qualification_reason,
            "next_recommended_action": c.next_recommended_action,
            "qualification_status": c.qualification_status,
        }
        for c in companies
    ]


@router.post("/qualification/companies/{company_id}/evaluate")
async def evaluate_one_company(
    company_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    company = (
        await db.execute(
            select(Company).where(Company.id == company_id, Company.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    res = await evaluate_company_qualification(db, user.team_id, company_id, DEFAULT_QUALIFICATION_THRESHOLDS)
    _audit(db, user, "company_qualified", "company", str(company_id), {"tier": res["priority_tier"], "fit": res["account_fit_score"]})
    await db.commit()
    return res


@router.post("/qualification/evaluate-all")
async def evaluate_all_companies(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    companies = list(
        (
            await db.execute(
                select(Company).where(Company.team_id == user.team_id, Company.is_deleted.is_(False))
            )
        ).scalars().all()
    )
    results = []
    for c in companies:
        results.append(await evaluate_company_qualification(db, user.team_id, c.id))
    await db.commit()
    tier_counts: Dict[str, int] = {}
    for r in results:
        t = r["priority_tier"]
        tier_counts[t] = tier_counts.get(t, 0) + 1
    return {"evaluated": len(results), "tier_counts": tier_counts}


@router.post("/qualification/companies/{company_id}/override")
async def override_qualification(
    company_id: uuid.UUID,
    payload: QualificationOverrideRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    company = (
        await db.execute(
            select(Company).where(Company.id == company_id, Company.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    prev = company.priority_tier
    company.priority_tier = payload.priority_tier
    company.qualification_decision = "manual_override"
    company.qualification_reason = f"Manual override ({prev} -> {payload.priority_tier}): {payload.reason}"
    company.qualification_status = "qualified" if payload.priority_tier in {"tier_1", "tier_2"} else (
        "disqualified" if payload.priority_tier == "disqualified" else "needs_research"
    )
    _audit(db, user, "qualification_overridden", "company", str(company.id), {"from": prev, "to": payload.priority_tier, "reason": payload.reason})
    await db.commit()
    return {"id": str(company.id), "priority_tier": company.priority_tier, "qualification_reason": company.qualification_reason}


# ---------------------------------------------------------------------------
# 5. Contact Relevance Scoring & Status Workflow
# ---------------------------------------------------------------------------

class ContactStatusUpdateRequest(BaseModel):
    contact_status: str = Field(..., pattern="^(discovered|needs_verification|verified|outdated|rejected|do_not_contact)$")
    verification_status: Optional[str] = Field(default=None, pattern="^(unverified|source_verified|user_verified|bounced)$")
    notes: Optional[str] = None


@router.post("/contacts/{contact_id}/score")
async def rescore_contact(
    contact_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    contact = (
        await db.execute(
            select(Contact).where(Contact.id == contact_id, Contact.team_id == user.team_id, Contact.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    sigs = list(
        (
            await db.execute(
                select(OperationalSignal).where(
                    OperationalSignal.company_id == contact.company_id,
                    OperationalSignal.team_id == user.team_id,
                )
            )
        ).scalars().all()
    )
    dept, sen = infer_department_and_seniority(contact.job_title)
    score, breakdown = score_contact_relevance(
        job_title=contact.job_title,
        department=dept,
        seniority=sen,
        verification_status=contact.verification_status,
        email=contact.email,
        signals=sigs,
    )
    contact.department = dept
    contact.seniority = sen
    contact.relevance_score = score
    contact.relevance_breakdown = breakdown
    await db.commit()
    return {"id": str(contact.id), "department": dept, "seniority": sen, "relevance_score": score, "breakdown": breakdown}


@router.post("/contacts/{contact_id}/status")
async def update_contact_status(
    contact_id: uuid.UUID,
    payload: ContactStatusUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    contact = (
        await db.execute(
            select(Contact).where(Contact.id == contact_id, Contact.team_id == user.team_id, Contact.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    contact.contact_status = payload.contact_status
    if payload.verification_status:
        contact.verification_status = payload.verification_status
    if payload.contact_status == "verified":
        contact.last_verified_at = datetime.now(timezone.utc)
        contact.confidence_level = "high"
    if payload.contact_status == "do_not_contact":
        contact.is_suppressed = True
        contact.suppression_reason = "do_not_contact"
        db.add(
            SuppressionEntry(
                team_id=user.team_id,
                email=contact.email,
                contact_id=contact.id,
                reason="do_not_contact",
                source="operator",
                notes=payload.notes,
                created_by=user.id,
            )
        )
    if payload.notes is not None:
        contact.notes = payload.notes
    _audit(db, user, "contact_status_updated", "contact", str(contact.id), {"status": payload.contact_status})
    await db.commit()
    return {"id": str(contact.id), "contact_status": contact.contact_status, "verification_status": contact.verification_status, "is_suppressed": contact.is_suppressed}


# ---------------------------------------------------------------------------
# 6. Outreach Versions, Reject, Follow-Up & Approved Execution
# ---------------------------------------------------------------------------

class DraftRejectRequest(BaseModel):
    reason: str = Field(..., min_length=3)


class DraftSendRequest(BaseModel):
    use_mock: bool = False
    follow_up_business_days: int = Field(default=4, ge=1, le=30)


class DraftEditVersionRequest(BaseModel):
    subject: Optional[str] = None
    email_body: Optional[str] = None
    linkedin_intro: Optional[str] = None
    follow_up_body: Optional[str] = None
    change_note: Optional[str] = "Operator edit"


@router.get("/outreach/email-provider-status")
async def email_provider_status(user: User = Depends(get_current_user)):
    return get_email_provider_status()


@router.get("/outreach/drafts/{draft_id}/versions")
async def get_draft_versions(
    draft_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = list(
        (
            await db.execute(
                select(OutreachVersion)
                .where(OutreachVersion.draft_id == draft_id, OutreachVersion.team_id == user.team_id)
                .order_by(OutreachVersion.version_number.desc())
            )
        ).scalars().all()
    )
    return [
        {
            "id": str(v.id),
            "version_number": v.version_number,
            "subject": v.subject,
            "email_body": v.email_body,
            "linkedin_intro": v.linkedin_intro,
            "follow_up_body": v.follow_up_body,
            "status_at_snapshot": v.status_at_snapshot,
            "change_note": v.change_note,
            "created_at": v.created_at.isoformat(),
        }
        for v in rows
    ]


@router.post("/outreach/drafts/{draft_id}/edit-version")
async def edit_draft_with_version(
    draft_id: uuid.UUID,
    payload: DraftEditVersionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    draft = (
        await db.execute(
            select(OutreachDraft).where(OutreachDraft.id == draft_id, OutreachDraft.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")

    # Save previous snapshot before updating
    db.add(
        OutreachVersion(
            team_id=user.team_id,
            draft_id=draft.id,
            version_number=draft.version_number,
            subject=draft.subject,
            email_body=draft.email_body,
            linkedin_intro=draft.linkedin_intro,
            follow_up_body=draft.follow_up_body,
            status_at_snapshot=draft.status,
            edited_by=user.id,
            change_note=f"Snapshot before edit: {payload.change_note}",
        )
    )
    if payload.subject is not None:
        draft.subject = payload.subject
    if payload.email_body is not None:
        draft.email_body = payload.email_body
    if payload.linkedin_intro is not None:
        draft.linkedin_intro = payload.linkedin_intro
    if payload.follow_up_body is not None:
        draft.follow_up_body = payload.follow_up_body
    draft.version_number += 1
    # Any edit after approval requires re-approval
    if draft.status == "approved":
        draft.status = "draft"
        draft.approved_at = None
        draft.approved_by = None

    await db.commit()
    return {"id": str(draft.id), "version_number": draft.version_number, "status": draft.status}


@router.post("/outreach/drafts/{draft_id}/reject")
async def reject_draft(
    draft_id: uuid.UUID,
    payload: DraftRejectRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    draft = (
        await db.execute(
            select(OutreachDraft).where(OutreachDraft.id == draft_id, OutreachDraft.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")
    draft.status = "rejected"
    draft.rejected_reason = payload.reason
    _audit(db, user, "outreach_draft_rejected", "outreach_draft", str(draft.id), {"reason": payload.reason})
    await db.commit()
    return {"id": str(draft.id), "status": draft.status, "rejected_reason": draft.rejected_reason}


@router.post("/outreach/drafts/{draft_id}/send")
async def send_approved_draft(
    draft_id: uuid.UUID,
    payload: DraftSendRequest = DraftSendRequest(),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    draft = (
        await db.execute(
            select(OutreachDraft).where(OutreachDraft.id == draft_id, OutreachDraft.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")

    if draft.status in {"sent", "sent_manual", "replied"}:
        raise HTTPException(status_code=409, detail="Draft has already been sent (duplicate send blocked).")
    if draft.status != "approved" or not draft.approved_at:
        raise HTTPException(status_code=400, detail="Explicit human approval is required before sending any outreach.")

    contact: Optional[Contact] = None
    if draft.contact_id:
        contact = (
            await db.execute(
                select(Contact).where(Contact.id == draft.contact_id, Contact.team_id == user.team_id)
            )
        ).scalar_one_or_none()

    recipient = draft.recipient_email or (contact.email if contact else None)
    if not recipient:
        raise HTTPException(status_code=400, detail="Recipient email address is required before sending.")

    if contact and contact.is_suppressed:
        raise HTTPException(status_code=400, detail="Contact is suppressed / Do Not Contact.")

    suppressed = (
        await db.execute(
            select(SuppressionEntry).where(
                SuppressionEntry.team_id == user.team_id,
                SuppressionEntry.email == recipient.lower(),
            )
        )
    ).scalar_one_or_none()
    if suppressed:
        raise HTTPException(status_code=400, detail=f"Recipient is on suppression list ({suppressed.reason}).")

    res = await send_authorized_email(
        recipient_email=recipient,
        subject=draft.subject,
        body=draft.email_body,
        draft_id=str(draft.id),
        force_mock=payload.use_mock,
    )

    now = datetime.now(timezone.utc)
    draft.sending_provider = res.provider
    draft.recipient_email = recipient
    draft.delivery_status = res.delivery_status
    draft.is_mock_send = res.is_mock

    if not res.success:
        draft.send_error = res.error
        await db.commit()
        raise HTTPException(status_code=502, detail=res.error or "Email provider send failed.")

    draft.status = "sent"
    draft.provider_message_id = res.message_id
    draft.provider_thread_id = res.thread_id
    draft.sent_at = now
    draft.send_error = None
    draft.follow_up_due_at = now + timedelta(days=payload.follow_up_business_days)

    if draft.lead_id:
        lead = (await db.execute(select(Lead).where(Lead.id == draft.lead_id))).scalar_one_or_none()
        if lead:
            lead.last_contacted_at = now
            lead.next_follow_up_at = draft.follow_up_due_at
            if lead.pipeline_stage in {"discovered", "research_completed", "qualified", "outreach_drafted", "outreach_approved"}:
                lead.pipeline_stage = "contacted"

    db.add(
        Task(
            team_id=user.team_id,
            lead_id=draft.lead_id,
            company_id=draft.company_id,
            assigned_to=user.id,
            title=f"Follow up on '{draft.subject[:80]}'",
            description=f"Review draft follow-up ({'mock send' if res.is_mock else res.provider}). Requires human review before sending.",
            task_type="follow_up",
            due_at=draft.follow_up_due_at,
            status="open",
        )
    )
    db.add(
        OutreachActivity(
            team_id=user.team_id,
            draft_id=draft.id,
            lead_id=draft.lead_id,
            company_id=draft.company_id,
            contact_id=draft.contact_id,
            actor_user_id=user.id,
            activity_type="email_sent" if not res.is_mock else "email_sent_mock",
            channel="email",
            summary=f"{'Mock-sent' if res.is_mock else 'Sent'} via {res.provider} to {recipient} (message_id={res.message_id}).",
            occurred_at=now,
        )
    )
    _audit(db, user, "outreach_sent", "outreach_draft", str(draft.id), {"provider": res.provider, "mock": res.is_mock, "message_id": res.message_id})
    await db.commit()
    return {
        "id": str(draft.id),
        "status": draft.status,
        "provider": res.provider,
        "message_id": res.message_id,
        "thread_id": res.thread_id,
        "is_mock_send": res.is_mock,
        "sent_at": now.isoformat(),
    }


# ---------------------------------------------------------------------------
# 7. Reply Intelligence & Suppression List
# ---------------------------------------------------------------------------

class ReplyCreateRequest(BaseModel):
    company_id: uuid.UUID
    contact_id: Optional[uuid.UUID] = None
    draft_id: Optional[uuid.UUID] = None
    sender_email: Optional[str] = None
    subject: str = Field(..., min_length=1, max_length=300)
    body: str = Field(..., min_length=1)
    message_id: Optional[str] = None
    thread_id: Optional[str] = None
    ingestion_source: str = "manual"


class SuppressionCreateRequest(BaseModel):
    email: Optional[str] = None
    domain: Optional[str] = None
    reason: str = "manual"
    notes: Optional[str] = None


@router.get("/replies")
async def list_replies(
    company_id: Optional[uuid.UUID] = None,
    classification: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Reply).where(Reply.team_id == user.team_id)
    if company_id:
        stmt = stmt.where(Reply.company_id == company_id)
    if classification:
        stmt = stmt.where(Reply.classification == classification)
    rows = list((await db.execute(stmt.order_by(Reply.received_at.desc()))).scalars().all())
    return [
        {
            "id": str(r.id),
            "company_id": str(r.company_id),
            "contact_id": str(r.contact_id) if r.contact_id else None,
            "draft_id": str(r.draft_id) if r.draft_id else None,
            "sender_email": r.sender_email,
            "subject": r.subject,
            "body": r.body,
            "received_at": r.received_at.isoformat(),
            "ingestion_source": r.ingestion_source,
            "classification": r.classification,
            "classification_confidence": r.classification_confidence,
            "classification_explanation": r.classification_explanation,
            "suggested_next_action": r.suggested_next_action,
            "suggested_response": r.suggested_response,
            "review_status": r.review_status,
        }
        for r in rows
    ]


@router.post("/replies", status_code=201)
async def ingest_reply(
    payload: ReplyCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    company = (
        await db.execute(
            select(Company).where(Company.id == payload.company_id, Company.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    if payload.message_id:
        dup = (
            await db.execute(
                select(Reply).where(Reply.team_id == user.team_id, Reply.message_id == payload.message_id)
            )
        ).scalar_one_or_none()
        if dup:
            return {"id": str(dup.id), "duplicate": True, "classification": dup.classification}

    cls = classify_reply(payload.subject, payload.body)
    now = datetime.now(timezone.utc)
    lead = (
        await db.execute(select(Lead).where(Lead.company_id == company.id, Lead.team_id == user.team_id))
    ).scalar_one_or_none()

    reply = Reply(
        team_id=user.team_id,
        company_id=company.id,
        contact_id=payload.contact_id,
        draft_id=payload.draft_id,
        lead_id=lead.id if lead else None,
        sender_email=payload.sender_email,
        subject=payload.subject,
        body=payload.body,
        message_id=payload.message_id,
        thread_id=payload.thread_id,
        received_at=now,
        ingestion_source=payload.ingestion_source,
        classification=str(cls["classification"]),
        classification_confidence=float(cls["confidence"]),
        classification_explanation=str(cls["explanation"]),
        suggested_next_action=str(cls["suggested_next_action"]),
        suggested_response=str(cls["suggested_response"]) if cls["suggested_response"] else None,
        review_status="needs_review",
    )
    db.add(reply)
    await db.flush()

    if payload.draft_id:
        draft = (await db.execute(select(OutreachDraft).where(OutreachDraft.id == payload.draft_id))).scalar_one_or_none()
        if draft:
            draft.status = "replied"
            draft.reply_sentiment = (
                "positive" if reply.classification in {"interested", "wants_meeting", "requests_info", "requests_pricing"}
                else ("negative" if reply.classification in {"unsubscribe", "not_interested", "negative"} else "neutral")
            )

    # Cancel open follow-up tasks upon any reply
    open_tasks = list(
        (
            await db.execute(
                select(Task).where(
                    Task.team_id == user.team_id,
                    Task.company_id == company.id,
                    Task.task_type == "follow_up",
                    Task.status == "open",
                )
            )
        ).scalars().all()
    )
    for t in open_tasks:
        t.status = "cancelled"

    # Immediately suppress on unsubscribe / negative opt-out
    if reply.classification in {"unsubscribe", "negative"}:
        email_to_block = (payload.sender_email or "").lower().strip() or None
        if payload.contact_id:
            contact = (await db.execute(select(Contact).where(Contact.id == payload.contact_id))).scalar_one_or_none()
            if contact:
                contact.is_suppressed = True
                contact.contact_status = "do_not_contact"
                contact.suppression_reason = reply.classification
                email_to_block = email_to_block or (contact.email or "").lower().strip() or None
        db.add(
            SuppressionEntry(
                team_id=user.team_id,
                email=email_to_block,
                contact_id=payload.contact_id,
                reason=reply.classification,
                source="reply_intelligence",
                notes=f"Auto-suppressed from reply '{payload.subject}'",
                created_by=user.id,
            )
        )

    if lead and lead.pipeline_stage in {"contacted", "outreach_drafted", "outreach_approved"}:
        lead.pipeline_stage = "replied"

    db.add(
        OutreachActivity(
            team_id=user.team_id,
            draft_id=payload.draft_id,
            lead_id=lead.id if lead else None,
            company_id=company.id,
            contact_id=payload.contact_id,
            actor_user_id=user.id,
            activity_type="reply_received",
            channel="email",
            outcome=reply.classification,
            summary=f"Reply classified as '{reply.classification}' ({int(reply.classification_confidence * 100)}% confidence): {payload.subject}",
            occurred_at=now,
        )
    )
    _audit(db, user, "reply_ingested", "reply", str(reply.id), {"classification": reply.classification})
    await db.commit()
    return {
        "id": str(reply.id),
        "duplicate": False,
        "classification": reply.classification,
        "classification_confidence": reply.classification_confidence,
        "classification_explanation": reply.classification_explanation,
        "suggested_next_action": reply.suggested_next_action,
        "suggested_response": reply.suggested_response,
        "follow_ups_cancelled": len(open_tasks),
    }


@router.patch("/replies/{reply_id}/review")
async def review_reply(
    reply_id: uuid.UUID,
    payload: Dict[str, str],
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    reply = (
        await db.execute(select(Reply).where(Reply.id == reply_id, Reply.team_id == user.team_id))
    ).scalar_one_or_none()
    if not reply:
        raise HTTPException(status_code=404, detail="Reply not found")
    if "review_status" in payload and payload["review_status"] in {"needs_review", "reviewed", "actioned", "dismissed"}:
        reply.review_status = payload["review_status"]
    await db.commit()
    return {"id": str(reply.id), "review_status": reply.review_status}


@router.get("/suppression")
async def list_suppression(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = list(
        (
            await db.execute(
                select(SuppressionEntry)
                .where(SuppressionEntry.team_id == user.team_id)
                .order_by(SuppressionEntry.created_at.desc())
            )
        ).scalars().all()
    )
    return [
        {
            "id": str(r.id),
            "email": r.email,
            "domain": r.domain,
            "reason": r.reason,
            "source": r.source,
            "notes": r.notes,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/suppression", status_code=201)
async def add_suppression(
    payload: SuppressionCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not payload.email and not payload.domain:
        raise HTTPException(status_code=400, detail="Provide email or domain")
    entry = SuppressionEntry(
        team_id=user.team_id,
        email=payload.email.lower().strip() if payload.email else None,
        domain=payload.domain.lower().strip() if payload.domain else None,
        reason=payload.reason,
        source="manual",
        notes=payload.notes,
        created_by=user.id,
    )
    db.add(entry)
    await db.commit()
    return {"id": str(entry.id), "email": entry.email, "domain": entry.domain, "reason": entry.reason}


@router.delete("/suppression/{entry_id}")
async def delete_suppression(
    entry_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entry = (
        await db.execute(
            select(SuppressionEntry).where(SuppressionEntry.id == entry_id, SuppressionEntry.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=404, detail="Suppression entry not found")
    await db.delete(entry)
    await db.commit()
    return {"deleted": True}


# ---------------------------------------------------------------------------
# 8. Meetings Management
# ---------------------------------------------------------------------------

class MeetingCreateRequest(BaseModel):
    company_id: uuid.UUID
    contact_id: Optional[uuid.UUID] = None
    title: str = Field(..., min_length=2, max_length=255)
    participants: List[str] = Field(default_factory=list)
    scheduled_at: datetime
    timezone: str = "America/New_York"
    duration_minutes: int = Field(default=30, ge=5, le=240)
    meeting_source: str = "manual"
    agenda: Optional[str] = None
    notes: Optional[str] = None


class MeetingUpdateRequest(BaseModel):
    status: Optional[str] = Field(default=None, pattern="^(scheduled|confirmed|completed|cancelled|rescheduled|no_show)$")
    outcome: Optional[str] = None
    next_steps: Optional[str] = None
    notes: Optional[str] = None
    scheduled_at: Optional[datetime] = None


@router.get("/meetings")
async def list_meetings(
    company_id: Optional[uuid.UUID] = None,
    status: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Meeting).where(Meeting.team_id == user.team_id)
    if company_id:
        stmt = stmt.where(Meeting.company_id == company_id)
    if status:
        stmt = stmt.where(Meeting.status == status)
    rows = list((await db.execute(stmt.order_by(Meeting.scheduled_at.desc()))).scalars().all())
    return [
        {
            "id": str(m.id),
            "company_id": str(m.company_id),
            "contact_id": str(m.contact_id) if m.contact_id else None,
            "title": m.title,
            "participants": m.participants,
            "scheduled_at": m.scheduled_at.isoformat(),
            "timezone": m.timezone,
            "duration_minutes": m.duration_minutes,
            "meeting_source": m.meeting_source,
            "status": m.status,
            "agenda": m.agenda,
            "notes": m.notes,
            "outcome": m.outcome,
            "next_steps": m.next_steps,
        }
        for m in rows
    ]


@router.post("/meetings", status_code=201)
async def create_meeting(
    payload: MeetingCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    company = (
        await db.execute(
            select(Company).where(Company.id == payload.company_id, Company.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    lead = (
        await db.execute(select(Lead).where(Lead.company_id == company.id, Lead.team_id == user.team_id))
    ).scalar_one_or_none()

    meeting = Meeting(
        team_id=user.team_id,
        company_id=company.id,
        lead_id=lead.id if lead else None,
        contact_id=payload.contact_id,
        owner_user_id=user.id,
        title=payload.title,
        participants=payload.participants,
        scheduled_at=payload.scheduled_at,
        timezone=payload.timezone,
        duration_minutes=payload.duration_minutes,
        meeting_source=payload.meeting_source,
        status="scheduled",
        agenda=payload.agenda,
        notes=payload.notes,
    )
    db.add(meeting)
    await db.flush()

    if lead and lead.pipeline_stage in {"discovered", "research_completed", "qualified", "outreach_drafted", "outreach_approved", "contacted", "replied"}:
        lead.pipeline_stage = "meeting_scheduled"

    db.add(
        OutreachActivity(
            team_id=user.team_id,
            lead_id=lead.id if lead else None,
            company_id=company.id,
            contact_id=payload.contact_id,
            actor_user_id=user.id,
            activity_type="meeting_booked",
            channel="meeting",
            summary=f"Meeting scheduled: '{meeting.title}' for {meeting.scheduled_at.isoformat()} ({meeting.timezone}).",
            occurred_at=datetime.now(timezone.utc),
        )
    )
    _audit(db, user, "meeting_created", "meeting", str(meeting.id))
    await db.commit()
    return {"id": str(meeting.id), "title": meeting.title, "status": meeting.status, "scheduled_at": meeting.scheduled_at.isoformat()}


@router.patch("/meetings/{meeting_id}")
async def update_meeting(
    meeting_id: uuid.UUID,
    payload: MeetingUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    meeting = (
        await db.execute(select(Meeting).where(Meeting.id == meeting_id, Meeting.team_id == user.team_id))
    ).scalar_one_or_none()
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")
    if payload.status:
        meeting.status = payload.status
    if payload.outcome is not None:
        meeting.outcome = payload.outcome
    if payload.next_steps is not None:
        meeting.next_steps = payload.next_steps
    if payload.notes is not None:
        meeting.notes = payload.notes
    if payload.scheduled_at is not None:
        meeting.scheduled_at = payload.scheduled_at
    _audit(db, user, "meeting_updated", "meeting", str(meeting.id), {"status": meeting.status})
    await db.commit()
    return {"id": str(meeting.id), "status": meeting.status, "outcome": meeting.outcome, "next_steps": meeting.next_steps}


# ---------------------------------------------------------------------------
# 9. Enhanced Opportunity / Deal Update
# ---------------------------------------------------------------------------

class DealUpdateRequest(BaseModel):
    stage: Optional[str] = None
    status: Optional[str] = Field(default=None, pattern="^(open|won|lost)$")
    value_usd: Optional[float] = None
    currency: Optional[str] = None
    probability: Optional[int] = Field(default=None, ge=0, le=100)
    next_action: Optional[str] = None
    next_action_date: Optional[datetime] = None
    notes: Optional[str] = None
    loss_reason: Optional[str] = None


@router.patch("/pipeline/deals/{deal_id}")
async def update_deal(
    deal_id: uuid.UUID,
    payload: DealUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    deal = (
        await db.execute(select(Deal).where(Deal.id == deal_id, Deal.team_id == user.team_id))
    ).scalar_one_or_none()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    for field in ("stage", "status", "value_usd", "currency", "probability", "next_action", "next_action_date", "notes", "loss_reason"):
        val = getattr(payload, field)
        if val is not None:
            setattr(deal, field, val)
    _audit(db, user, "deal_updated", "deal", str(deal.id), {"stage": deal.stage, "status": deal.status})
    await db.commit()
    return {
        "id": str(deal.id),
        "title": deal.title,
        "stage": deal.stage,
        "status": deal.status,
        "value_usd": deal.value_usd,
        "currency": deal.currency,
        "probability": deal.probability,
        "next_action": deal.next_action,
        "loss_reason": deal.loss_reason,
    }


# ---------------------------------------------------------------------------
# 10. Unified Company Activity Timeline
# ---------------------------------------------------------------------------

@router.get("/companies/{company_id}/timeline")
async def company_timeline(
    company_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    company = (
        await db.execute(
            select(Company).where(Company.id == company_id, Company.team_id == user.team_id)
        )
    ).scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    events: List[Dict[str, Any]] = [
        {
            "event_type": "company_discovered",
            "timestamp": company.discovered_at.isoformat(),
            "title": f"Company discovered via {company.discovery_source}",
            "detail": company.website,
        }
    ]

    for j in (
        await db.execute(select(ResearchJob).where(ResearchJob.company_id == company_id, ResearchJob.team_id == user.team_id))
    ).scalars().all():
        events.append({
            "event_type": f"research_{j.status}",
            "timestamp": (j.completed_at or j.created_at).isoformat(),
            "title": f"Research job {j.status}",
            "detail": f"{j.pages_crawled} page(s), {j.evidence_found} evidence, {j.signals_found} signal(s)",
        })

    for jp in (
        await db.execute(select(JobPosting).where(JobPosting.company_id == company_id, JobPosting.team_id == user.team_id))
    ).scalars().all():
        events.append({
            "event_type": "job_posting_discovered",
            "timestamp": jp.retrieved_at.isoformat(),
            "title": f"Job posting ingested: {jp.title}",
            "detail": f"Source: {jp.ats_provider}",
        })

    for c in (
        await db.execute(select(Contact).where(Contact.company_id == company_id, Contact.team_id == user.team_id, Contact.is_deleted.is_(False)))
    ).scalars().all():
        events.append({
            "event_type": "contact_discovered",
            "timestamp": c.collected_at.isoformat(),
            "title": f"Contact added: {c.full_name} ({c.job_title})",
            "detail": f"Status: {c.contact_status} | Relevance: {c.relevance_score}/100",
        })

    for act in (
        await db.execute(select(OutreachActivity).where(OutreachActivity.company_id == company_id, OutreachActivity.team_id == user.team_id))
    ).scalars().all():
        events.append({
            "event_type": act.activity_type,
            "timestamp": act.occurred_at.isoformat(),
            "title": act.summary,
            "detail": f"Channel: {act.channel}" + (f" | Outcome: {act.outcome}" if act.outcome else ""),
        })

    for d in (
        await db.execute(select(Deal).where(Deal.company_id == company_id, Deal.team_id == user.team_id))
    ).scalars().all():
        events.append({
            "event_type": f"deal_{d.status}",
            "timestamp": d.updated_at.isoformat(),
            "title": f"Opportunity: {d.title} ({d.stage})",
            "detail": f"Status: {d.status}" + (f" | Value: {d.currency} {d.value_usd}" if d.value_usd is not None else ""),
        })

    events.sort(key=lambda e: e["timestamp"], reverse=True)
    return {"company_id": str(company_id), "events": events}


# ---------------------------------------------------------------------------
# 11. Customer Acquisition Funnel Analytics (Real DB + Zero-Safe Denominators)
# ---------------------------------------------------------------------------

@router.get("/analytics/funnel")
async def get_funnel_analytics(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    tid = user.team_id
    companies = list(
        (await db.execute(select(Company).where(Company.team_id == tid, Company.is_deleted.is_(False)))).scalars().all()
    )
    total_companies = len(companies)
    verified_websites = sum(1 for c in companies if c.domain_verification_status == "verified")
    researched = sum(1 for c in companies if c.research_status == "completed")
    needs_review = sum(1 for c in companies if c.relevance_classification == "needs_review" or c.research_status == "failed")
    strong_evidence = sum(1 for c in companies if c.research_fit_tier == "strong_fit")
    qualified = sum(1 for c in companies if c.priority_tier in {"tier_1", "tier_2"} or c.qualification_status == "qualified")

    contacts = list(
        (await db.execute(select(Contact).where(Contact.team_id == tid, Contact.is_deleted.is_(False)))).scalars().all()
    )
    total_contacts = len(contacts)
    verified_contacts = sum(1 for c in contacts if c.verification_status in {"source_verified", "user_verified"} or c.contact_status == "verified")
    companies_with_contacts = len({c.company_id for c in contacts})

    drafts = list((await db.execute(select(OutreachDraft).where(OutreachDraft.team_id == tid))).scalars().all())
    total_drafts = len(drafts)
    approved_drafts = sum(1 for d in drafts if d.status in {"approved", "sent", "sent_manual", "replied"})
    mock_sent_drafts = sum(1 for d in drafts if getattr(d, "is_mock_send", False))
    actual_sent_drafts = sum(
        1 for d in drafts if d.status in {"sent", "sent_manual", "replied"} and not getattr(d, "is_mock_send", False)
    )
    sent_drafts = actual_sent_drafts + mock_sent_drafts
    companies_with_outreach = len({d.company_id for d in drafts})

    replies = list((await db.execute(select(Reply).where(Reply.team_id == tid))).scalars().all())
    total_replies = len(replies)
    positive_replies = sum(1 for r in replies if r.classification in {"interested", "wants_meeting", "requests_info", "requests_pricing"})

    meetings = list((await db.execute(select(Meeting).where(Meeting.team_id == tid))).scalars().all())
    total_meetings = len(meetings)

    deals = list((await db.execute(select(Deal).where(Deal.team_id == tid))).scalars().all())
    active_deals = sum(1 for d in deals if d.status == "open")
    won_deals = sum(1 for d in deals if d.status == "won")
    pipeline_value = sum((d.value_usd or 0.0) for d in deals if d.status == "open" and d.value_usd is not None)
    deals_with_value = sum(1 for d in deals if d.status == "open" and d.value_usd is not None)

    by_category: Dict[str, Dict[str, int]] = {}
    for c in companies:
        cat = c.insurance_category or "other"
        bucket = by_category.setdefault(cat, {"companies": 0, "researched": 0, "qualified": 0})
        bucket["companies"] += 1
        if c.research_status == "completed":
            bucket["researched"] += 1
        if c.priority_tier in {"tier_1", "tier_2"}:
            bucket["qualified"] += 1

    by_department: Dict[str, Dict[str, int]] = {}
    for ct in contacts:
        dept = ct.department or "Other"
        bucket = by_department.setdefault(dept, {"contacts": 0, "verified": 0})
        bucket["contacts"] += 1
        if ct.verification_status in {"source_verified", "user_verified"} or ct.contact_status == "verified":
            bucket["verified"] += 1

    researched_ids = {c.id for c in companies if c.research_status == "completed"}
    qualified_ids = {c.id for c in companies if c.priority_tier in {"tier_1", "tier_2"} or c.qualification_status == "qualified"}
    qualified_from_researched = len(researched_ids & qualified_ids)
    contact_company_ids = {c.company_id for c in contacts}
    qualified_with_contacts = len(qualified_ids & contact_company_ids)
    outreach_company_ids = {d.company_id for d in drafts}
    contacted_with_outreach = len(contact_company_ids & outreach_company_ids)
    sent_draft_ids = {d.id for d in drafts if d.status in {"sent", "sent_manual", "replied"}}
    sent_with_replies = len({r.draft_id for r in replies if r.draft_id in sent_draft_ids})
    reply_company_ids = {r.company_id for r in replies}
    meeting_company_ids = {m.company_id for m in meetings}
    meetings_from_replies = len(reply_company_ids & meeting_company_ids)
    deal_company_ids = {d.company_id for d in deals}
    deals_from_meetings = len(meeting_company_ids & deal_company_ids)
    won_deal_ids = {d.id for d in deals if d.status == "won"}

    conversions = [
        {"stage": "Discovery to Research", "numerator": len(researched_ids), "denominator": total_companies, "rate_pct": _safe_rate(len(researched_ids), total_companies)},
        {"stage": "Research to Qualified", "numerator": qualified_from_researched, "denominator": len(researched_ids), "rate_pct": _safe_rate(qualified_from_researched, len(researched_ids))},
        {"stage": "Qualified to Contact", "numerator": qualified_with_contacts, "denominator": len(qualified_ids), "rate_pct": _safe_rate(qualified_with_contacts, len(qualified_ids))},
        {"stage": "Contact to Outreach", "numerator": contacted_with_outreach, "denominator": len(contact_company_ids), "rate_pct": _safe_rate(contacted_with_outreach, len(contact_company_ids))},
        {"stage": "Outreach Sent to Reply", "numerator": sent_with_replies, "denominator": sent_drafts, "rate_pct": _safe_rate(sent_with_replies, sent_drafts)},
        {"stage": "Reply to Meeting", "numerator": meetings_from_replies, "denominator": len(reply_company_ids), "rate_pct": _safe_rate(meetings_from_replies, len(reply_company_ids))},
        {"stage": "Meeting to Opportunity", "numerator": deals_from_meetings, "denominator": len(meeting_company_ids), "rate_pct": _safe_rate(deals_from_meetings, len(meeting_company_ids))},
        {"stage": "Opportunity to Won", "numerator": len(won_deal_ids), "denominator": len(deals), "rate_pct": _safe_rate(len(won_deal_ids), len(deals))},
    ]

    return {
        "counts": {
            "total_companies": total_companies,
            "verified_websites": verified_websites,
            "researched_companies": researched,
            "research_needs_review": needs_review,
            "strong_evidence_companies": strong_evidence,
            "qualified_prospects": qualified,
            "total_contacts": total_contacts,
            "verified_contacts": verified_contacts,
            "outreach_drafts": total_drafts,
            "approved_outreach": approved_drafts,
            "emails_sent": sent_drafts,
            "actual_emails_sent": actual_sent_drafts,
            "mock_emails_sent": mock_sent_drafts,
            "replies_received": total_replies,
            "positive_replies": positive_replies,
            "meetings_booked": total_meetings,
            "active_opportunities": active_deals,
            "won_opportunities": won_deals,
            "pipeline_value_usd": round(pipeline_value, 2) if deals_with_value > 0 else None,
            "deals_with_value": deals_with_value,
        },
        "conversions": conversions,
        "by_category": by_category,
        "by_department": by_department,
    }


@router.get("/analytics/funnel.csv")
async def export_funnel_csv(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    data = await get_funnel_analytics(user=user, db=db)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Stage", "Numerator", "Denominator", "Rate %"])
    for row in data["conversions"]:
        writer.writerow([row["stage"], row["numerator"], row["denominator"], row["rate_pct"] if row["rate_pct"] is not None else "N/A"])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=ramain_funnel_analytics.csv"},
    )
