"""Outreach generation, human review/approval, manual sending, and reply tracking routes."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_context, require_roles
from app.db.session import get_db
from app.models.company import Company
from app.models.crm import Contact, Lead
from app.models.outreach import OutreachActivity, OutreachDraft
from app.schemas.outreach import (
    GenerateOutreachRequest,
    OutreachActivityResponse,
    OutreachDraftResponse,
    OutreachDraftUpdate,
    OutreachReplyRequest,
)
from app.services.events import emit_lifecycle_event
from app.services.outreach import generate_outreach_draft

router = APIRouter(prefix="/outreach", tags=["Outreach Engine"])


async def _to_draft_response(db: AsyncSession, d: OutreachDraft) -> OutreachDraftResponse:
    comp_name = (
        await db.execute(select(Company.name).where(Company.id == d.company_id, Company.team_id == d.team_id))
    ).scalar_one_or_none()
    contact_name = None
    contact_title = None
    if d.contact_id:
        c = (
            await db.execute(select(Contact).where(Contact.id == d.contact_id, Contact.team_id == d.team_id))
        ).scalar_one_or_none()
        if c:
            contact_name = c.full_name
            contact_title = c.job_title

    return OutreachDraftResponse(
        id=d.id,
        company_id=d.company_id,
        company_name=comp_name,
        lead_id=d.lead_id,
        contact_id=d.contact_id,
        contact_name=contact_name,
        contact_title=contact_title,
        subject=d.subject,
        email_body=d.email_body,
        linkedin_intro=d.linkedin_intro,
        follow_up_body=d.follow_up_body,
        targeting_reason=d.targeting_reason,
        evidence_used=d.evidence_used,
        generation_method=d.generation_method,
        status=d.status,
        delivery_status=getattr(d, "delivery_status", None),
        is_mock_send=bool(getattr(d, "is_mock_send", False)),
        sending_provider=getattr(d, "sending_provider", None),
        rejected_reason=getattr(d, "rejected_reason", None),
        version_number=int(getattr(d, "version_number", 1) or 1),
        reply_sentiment=d.reply_sentiment,
        approved_at=d.approved_at,
        sent_at=d.sent_at,
        follow_up_due_at=d.follow_up_due_at,
        created_at=d.created_at,
    )


@router.get("/drafts", response_model=List[OutreachDraftResponse])
async def list_drafts(
    status: Optional[str] = None,
    company_id: Optional[uuid.UUID] = None,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(OutreachDraft).where(OutreachDraft.team_id == ctx.team.id)
    if status:
        stmt = stmt.where(OutreachDraft.status == status)
    if company_id:
        stmt = stmt.where(OutreachDraft.company_id == company_id)
    stmt = stmt.order_by(OutreachDraft.created_at.desc()).limit(100)
    rows = (await db.execute(stmt)).scalars().all()
    return [await _to_draft_response(db, r) for r in rows]


@router.post("/generate", response_model=OutreachDraftResponse, status_code=201)
async def create_outreach_draft(
    payload: GenerateOutreachRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    comp = (
        await db.execute(
            select(Company).where(
                Company.id == payload.company_id,
                Company.team_id == ctx.team.id,
                Company.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if comp is None:
        raise HTTPException(status_code=404, detail="Company not found")

    draft = await generate_outreach_draft(
        db=db,
        team_id=ctx.team.id,
        company_id=comp.id,
        actor_user_id=ctx.user.id,
        contact_id=payload.contact_id,
        signal_id=payload.signal_id,
        custom_angle=payload.custom_angle,
    )
    await emit_lifecycle_event(
        db=db,
        team_id=ctx.team.id,
        event_name="outreach_draft_generated",
        entity_type="outreach_draft",
        entity_id=str(draft.id),
        payload={"draft_id": str(draft.id), "company_id": str(comp.id)},
        actor_user_id=ctx.user.id,
    )
    await db.commit()
    await db.refresh(draft)
    return await _to_draft_response(db, draft)


@router.patch("/drafts/{draft_id}", response_model=OutreachDraftResponse)
async def update_draft(
    draft_id: uuid.UUID,
    payload: OutreachDraftUpdate,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    draft = (
        await db.execute(
            select(OutreachDraft).where(OutreachDraft.id == draft_id, OutreachDraft.team_id == ctx.team.id)
        )
    ).scalar_one_or_none()
    if draft is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if draft.status in {"sent_manual", "replied"}:
        raise HTTPException(status_code=400, detail="Cannot edit an outreach draft after it has been sent")

    for field_name, val in payload.model_dump(exclude_unset=True).items():
        setattr(draft, field_name, val)

    await db.commit()
    await db.refresh(draft)
    return await _to_draft_response(db, draft)


@router.post("/drafts/{draft_id}/approve", response_model=OutreachDraftResponse)
async def approve_draft(
    draft_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    draft = (
        await db.execute(
            select(OutreachDraft).where(OutreachDraft.id == draft_id, OutreachDraft.team_id == ctx.team.id)
        )
    ).scalar_one_or_none()
    if draft is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if draft.status != "draft":
        raise HTTPException(status_code=400, detail=f"Only draft messages can be approved (current status: {draft.status})")

    now = datetime.now(timezone.utc)
    draft.status = "approved"
    draft.approved_by = ctx.user.id
    draft.approved_at = now

    if draft.lead_id:
        lead = (
            await db.execute(select(Lead).where(Lead.id == draft.lead_id, Lead.team_id == ctx.team.id))
        ).scalar_one_or_none()
        if lead and lead.pipeline_stage in {
            "discovered",
            "research_completed",
            "qualified",
            "decision_maker_identified",
            "outreach_drafted",
        }:
            lead.pipeline_stage = "outreach_approved"

    db.add(
        OutreachActivity(
            team_id=ctx.team.id,
            draft_id=draft.id,
            lead_id=draft.lead_id,
            company_id=draft.company_id,
            contact_id=draft.contact_id,
            actor_user_id=ctx.user.id,
            activity_type="draft_approved",
            channel="email",
            summary=f"Approved outreach draft '{draft.subject}'.",
            occurred_at=now,
        )
    )
    await db.commit()
    await db.refresh(draft)
    return await _to_draft_response(db, draft)


@router.post("/drafts/{draft_id}/mark-sent", response_model=OutreachDraftResponse)
async def mark_draft_sent(
    draft_id: uuid.UUID,
    follow_up_days: int = Query(default=4, ge=1, le=30),
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    draft = (
        await db.execute(
            select(OutreachDraft).where(OutreachDraft.id == draft_id, OutreachDraft.team_id == ctx.team.id)
        )
    ).scalar_one_or_none()
    if draft is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if draft.status != "approved":
        raise HTTPException(
            status_code=400,
            detail=f"Outreach draft must be in 'approved' status before marking as sent (current status: {draft.status})",
        )

    now = datetime.now(timezone.utc)
    draft.status = "sent_manual"
    draft.sent_at = now
    draft.follow_up_due_at = now + timedelta(days=follow_up_days)

    if draft.lead_id:
        lead = (
            await db.execute(select(Lead).where(Lead.id == draft.lead_id, Lead.team_id == ctx.team.id))
        ).scalar_one_or_none()
        if lead:
            lead.pipeline_stage = "contacted"
            lead.last_contacted_at = now
            lead.next_follow_up_at = draft.follow_up_due_at

    db.add(
        OutreachActivity(
            team_id=ctx.team.id,
            draft_id=draft.id,
            lead_id=draft.lead_id,
            company_id=draft.company_id,
            contact_id=draft.contact_id,
            actor_user_id=ctx.user.id,
            activity_type="sent_manual",
            channel="email",
            summary=f"Outreach sent manually; follow-up scheduled in {follow_up_days} days.",
            occurred_at=now,
        )
    )
    await emit_lifecycle_event(
        db=db,
        team_id=ctx.team.id,
        event_name="outreach_sent_manual",
        entity_type="outreach_draft",
        entity_id=str(draft.id),
        payload={"draft_id": str(draft.id), "company_id": str(draft.company_id)},
        actor_user_id=ctx.user.id,
    )
    await db.commit()
    await db.refresh(draft)
    return await _to_draft_response(db, draft)


@router.post("/drafts/{draft_id}/reply", response_model=OutreachDraftResponse)
async def log_reply(
    draft_id: uuid.UUID,
    payload: OutreachReplyRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    draft = (
        await db.execute(
            select(OutreachDraft).where(OutreachDraft.id == draft_id, OutreachDraft.team_id == ctx.team.id)
        )
    ).scalar_one_or_none()
    if draft is None:
        raise HTTPException(status_code=404, detail="Outreach draft not found")
    if draft.status not in {"sent_manual", "replied"}:
        raise HTTPException(
            status_code=400,
            detail=f"Replies can only be logged after a draft has been marked sent (current status: {draft.status})",
        )

    now = datetime.now(timezone.utc)
    draft.status = "replied"
    draft.reply_sentiment = payload.sentiment

    if draft.lead_id:
        lead = (
            await db.execute(select(Lead).where(Lead.id == draft.lead_id, Lead.team_id == ctx.team.id))
        ).scalar_one_or_none()
        if lead:
            lead.pipeline_stage = "meeting_scheduled" if payload.meeting_booked else "replied"

    db.add(
        OutreachActivity(
            team_id=ctx.team.id,
            draft_id=draft.id,
            lead_id=draft.lead_id,
            company_id=draft.company_id,
            contact_id=draft.contact_id,
            actor_user_id=ctx.user.id,
            activity_type="meeting_booked" if payload.meeting_booked else "reply_logged",
            channel="email",
            outcome="meeting_booked" if payload.meeting_booked else payload.sentiment,
            summary=payload.summary,
            occurred_at=now,
        )
    )
    await emit_lifecycle_event(
        db=db,
        team_id=ctx.team.id,
        event_name="meeting_booked" if payload.meeting_booked else "reply_received",
        entity_type="outreach_draft",
        entity_id=str(draft.id),
        payload={"draft_id": str(draft.id), "sentiment": payload.sentiment, "meeting_booked": payload.meeting_booked},
        actor_user_id=ctx.user.id,
        notify_title="Meeting Booked" if payload.meeting_booked else "Prospect Replied",
        notify_message=payload.summary,
    )
    await db.commit()
    await db.refresh(draft)
    return await _to_draft_response(db, draft)


@router.get("/activities", response_model=List[OutreachActivityResponse])
async def list_activities(
    company_id: Optional[uuid.UUID] = None,
    lead_id: Optional[uuid.UUID] = None,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(OutreachActivity).where(OutreachActivity.team_id == ctx.team.id)
    if company_id:
        stmt = stmt.where(OutreachActivity.company_id == company_id)
    if lead_id:
        stmt = stmt.where(OutreachActivity.lead_id == lead_id)
    stmt = stmt.order_by(OutreachActivity.occurred_at.desc()).limit(100)
    return list((await db.execute(stmt)).scalars().all())
