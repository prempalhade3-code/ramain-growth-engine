"""Leads prioritization, scoring breakdown (batch-hydrated, no N+1), overrides, and approval routes."""

import uuid
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_context, require_roles
from app.db.session import get_db
from app.models.company import Company, Evidence, OperationalSignal
from app.models.crm import Contact, Lead, LeadScore
from app.models.outreach import OutreachDraft
from app.schemas.common import PaginatedResponse
from app.schemas.crm import (
    LeadApproveRequest,
    LeadResponse,
    LeadScoreHistoryResponse,
    ScoreOverrideRequest,
)
from app.services.events import emit_lifecycle_event
from app.services.scoring import override_lead_score, recalculate_lead_score

router = APIRouter(prefix="/leads", tags=["Leads & Qualification"])


async def _hydrate_leads_batch(db: AsyncSession, team_id: uuid.UUID, rows: List[Tuple[Lead, Company]]) -> List[LeadResponse]:
    """Hydrate signal/evidence counts, primary contacts, and latest outreach status in bulk queries."""
    if not rows:
        return []
    company_ids = [c.id for _, c in rows]

    sig_counts = dict(
        (
            await db.execute(
                select(OperationalSignal.company_id, func.count(OperationalSignal.id))
                .where(OperationalSignal.team_id == team_id, OperationalSignal.company_id.in_(company_ids))
                .group_by(OperationalSignal.company_id)
            )
        ).all()
    )
    ev_counts = dict(
        (
            await db.execute(
                select(Evidence.company_id, func.count(Evidence.id))
                .where(Evidence.team_id == team_id, Evidence.company_id.in_(company_ids))
                .group_by(Evidence.company_id)
            )
        ).all()
    )

    contact_rows = (
        await db.execute(
            select(Contact).where(
                Contact.team_id == team_id,
                Contact.company_id.in_(company_ids),
                Contact.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    contacts_by_id: Dict[uuid.UUID, Contact] = {c.id: c for c in contact_rows}
    first_contact_by_company: Dict[uuid.UUID, Contact] = {}
    for c in contact_rows:
        first_contact_by_company.setdefault(c.company_id, c)

    draft_rows = (
        await db.execute(
            select(OutreachDraft.company_id, OutreachDraft.status)
            .where(OutreachDraft.team_id == team_id, OutreachDraft.company_id.in_(company_ids))
            .order_by(OutreachDraft.created_at.desc())
        )
    ).all()
    latest_draft_by_company: Dict[uuid.UUID, str] = {}
    for cid, status in draft_rows:
        latest_draft_by_company.setdefault(cid, status)

    items: List[LeadResponse] = []
    for lead, company in rows:
        primary = contacts_by_id.get(lead.primary_contact_id) if lead.primary_contact_id else None
        if primary is None:
            primary = first_contact_by_company.get(company.id)
        items.append(
            LeadResponse(
                id=lead.id,
                company_id=company.id,
                company_name=company.name,
                company_domain=company.domain,
                industry=company.industry,
                research_status=company.research_status,
                pipeline_stage=lead.pipeline_stage,
                current_score=lead.current_score,
                priority=lead.priority,
                is_human_approved=lead.is_human_approved,
                is_manual_override=lead.is_manual_override,
                override_reason=lead.override_reason,
                disqualification_reason=lead.disqualification_reason,
                score_breakdown=lead.score_breakdown,
                missing_evidence=lead.missing_evidence,
                negative_evidence=list(lead.negative_evidence or []),
                signal_count=int(sig_counts.get(company.id, 0)),
                evidence_count=int(ev_counts.get(company.id, 0)),
                primary_contact_name=primary.full_name if primary else None,
                primary_contact_title=primary.job_title if primary else None,
                outreach_status=latest_draft_by_company.get(company.id),
                owner_user_id=lead.owner_user_id,
                last_contacted_at=lead.last_contacted_at,
                next_follow_up_at=lead.next_follow_up_at,
                updated_at=lead.updated_at,
            )
        )
    return items


@router.get("", response_model=PaginatedResponse[LeadResponse])
async def list_leads(
    search: Optional[str] = None,
    priority: Optional[str] = None,
    pipeline_stage: Optional[str] = None,
    industry: Optional[str] = None,
    min_score: Optional[int] = Query(default=None, ge=0, le=100),
    sort_by: str = Query(default="current_score", pattern="^(current_score|updated_at)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Lead, Company)
        .join(Company, Company.id == Lead.company_id)
        .where(
            Lead.team_id == ctx.team.id,
            Lead.is_deleted.is_(False),
            Company.is_deleted.is_(False),
        )
    )
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(Company.name.ilike(like), Company.domain.ilike(like)))
    if priority:
        stmt = stmt.where(Lead.priority == priority)
    if pipeline_stage:
        stmt = stmt.where(Lead.pipeline_stage == pipeline_stage)
    if industry:
        stmt = stmt.where(Company.industry == industry)
    if min_score is not None:
        stmt = stmt.where(Lead.current_score >= min_score)

    total = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0)
    col = getattr(Lead, sort_by)
    stmt = stmt.order_by(col.asc() if sort_dir == "asc" else col.desc())
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)

    rows = list((await db.execute(stmt)).all())
    items = await _hydrate_leads_batch(db, ctx.team.id, rows)
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/{lead_id}/score-history", response_model=List[LeadScoreHistoryResponse])
async def get_score_history(
    lead_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    exists = (
        await db.execute(select(Lead.id).where(Lead.id == lead_id, Lead.team_id == ctx.team.id, Lead.is_deleted.is_(False)))
    ).scalar_one_or_none()
    if exists is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    res = await db.execute(
        select(LeadScore)
        .where(LeadScore.lead_id == lead_id, LeadScore.team_id == ctx.team.id)
        .order_by(LeadScore.scored_at.desc())
    )
    return list(res.scalars().all())


@router.post("/{lead_id}/override", response_model=LeadResponse)
async def override_score(
    lead_id: uuid.UUID,
    payload: ScoreOverrideRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead"])),
    db: AsyncSession = Depends(get_db),
):
    lead_res = await db.execute(
        select(Lead).where(Lead.id == lead_id, Lead.team_id == ctx.team.id, Lead.is_deleted.is_(False))
    )
    if lead_res.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Lead not found")

    lead = await override_lead_score(
        db=db,
        team_id=ctx.team.id,
        lead_id=lead_id,
        new_score=payload.score,
        reason=payload.reason,
        actor_user_id=ctx.user.id,
    )
    await db.commit()
    comp = (await db.execute(select(Company).where(Company.id == lead.company_id))).scalar_one()
    return (await _hydrate_leads_batch(db, ctx.team.id, [(lead, comp)]))[0]


@router.post("/{lead_id}/approve", response_model=LeadResponse)
async def approve_lead(
    lead_id: uuid.UUID,
    payload: LeadApproveRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Lead, Company)
        .join(Company, Company.id == Lead.company_id)
        .where(Lead.id == lead_id, Lead.team_id == ctx.team.id, Lead.is_deleted.is_(False))
    )
    row = res.first()
    if row is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead, company = row

    lead.is_human_approved = payload.approved
    if payload.approved:
        company.qualification_status = "qualified"
        if lead.pipeline_stage in {"discovered", "research_pending", "research_completed"}:
            lead.pipeline_stage = "qualified"
        await emit_lifecycle_event(
            db=db,
            team_id=ctx.team.id,
            event_name="lead_approved",
            entity_type="lead",
            entity_id=str(lead.id),
            payload={"lead_id": str(lead.id), "company_id": str(company.id), "score": lead.current_score},
            actor_user_id=ctx.user.id,
            notify_title="Lead Approved",
            notify_message=f"{company.name} approved for outreach (score {lead.current_score}).",
        )
    else:
        company.qualification_status = "disqualified"
        lead.pipeline_stage = "disqualified"
        lead.disqualification_reason = payload.disqualification_reason or "Disqualified by reviewer"

    await db.commit()
    return (await _hydrate_leads_batch(db, ctx.team.id, [(lead, company)]))[0]


@router.post("/{lead_id}/recalculate", response_model=LeadResponse)
async def recalc_lead(
    lead_id: uuid.UUID,
    reset_override: bool = False,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Lead).where(Lead.id == lead_id, Lead.team_id == ctx.team.id, Lead.is_deleted.is_(False))
    )
    lead = res.scalar_one_or_none()
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")

    updated = await recalculate_lead_score(
        db=db,
        team_id=ctx.team.id,
        company_id=lead.company_id,
        actor_user_id=ctx.user.id,
        force_override_reset=reset_override,
    )
    await db.commit()
    comp = (await db.execute(select(Company).where(Company.id == updated.company_id))).scalar_one()
    return (await _hydrate_leads_batch(db, ctx.team.id, [(updated, comp)]))[0]
