"""CRM Pipeline stages, Kanban board, deals, follow-up tasks, and notes routes."""

import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_context, require_roles
from app.db.session import get_db
from app.models.company import Company
from app.models.crm import Deal, Lead, Note, PipelineStage, Task
from app.models.outreach import OutreachActivity
from app.schemas.crm import (
    DealCreate,
    DealResponse,
    LeadStageUpdateRequest,
    NoteCreate,
    NoteResponse,
    PipelineStageResponse,
    TaskCreate,
    TaskResponse,
)
from app.services.bootstrap import DEFAULT_PIPELINE_STAGES
from app.services.events import emit_lifecycle_event

router = APIRouter(tags=["CRM Pipeline & Tasks"])


@router.get("/pipeline/stages", response_model=List[PipelineStageResponse])
async def list_pipeline_stages(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(PipelineStage)
        .where(PipelineStage.team_id == ctx.team.id)
        .order_by(PipelineStage.position.asc())
    )
    return list(res.scalars().all())


@router.get("/pipeline/board")
async def get_pipeline_board(
    industry: Optional[str] = None,
    priority: Optional[str] = None,
    search: Optional[str] = None,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    stages = list(
        (
            await db.execute(
                select(PipelineStage)
                .where(PipelineStage.team_id == ctx.team.id)
                .order_by(PipelineStage.position.asc())
            )
        ).scalars().all()
    )

    stmt = (
        select(Lead, Company)
        .join(Company, Company.id == Lead.company_id)
        .where(
            Lead.team_id == ctx.team.id,
            Lead.is_deleted.is_(False),
            Company.is_deleted.is_(False),
        )
    )
    if industry:
        stmt = stmt.where(Company.industry == industry)
    if priority:
        stmt = stmt.where(Lead.priority == priority)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(Company.name.ilike(like) | Company.domain.ilike(like))

    rows = (await db.execute(stmt.order_by(Lead.current_score.desc()))).all()

    deals_res = await db.execute(select(Deal).where(Deal.team_id == ctx.team.id))
    deal_by_lead: Dict[uuid.UUID, Deal] = {d.lead_id: d for d in deals_res.scalars().all()}

    columns: Dict[str, List[dict]] = {s.key: [] for s in stages}
    for lead, comp in rows:
        deal = deal_by_lead.get(lead.id)
        item = {
            "lead_id": str(lead.id),
            "company_id": str(comp.id),
            "company_name": comp.name,
            "domain": comp.domain,
            "industry": comp.industry,
            "score": lead.current_score,
            "priority": lead.priority,
            "pipeline_stage": lead.pipeline_stage,
            "is_human_approved": lead.is_human_approved,
            "disqualification_reason": lead.disqualification_reason,
            "deal_value_usd": deal.value_usd if deal else None,
            "next_follow_up_at": lead.next_follow_up_at.isoformat() if lead.next_follow_up_at else None,
        }
        columns.setdefault(lead.pipeline_stage, []).append(item)

    return {
        "stages": [
            {
                "key": s.key,
                "label": s.label,
                "position": s.position,
                "is_terminal": s.is_terminal,
                "items": columns.get(s.key, []),
            }
            for s in stages
        ]
    }


@router.patch("/pipeline/leads/{lead_id}/stage")
async def update_lead_stage(
    lead_id: uuid.UUID,
    payload: LeadStageUpdateRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    valid_keys = {k for k, _, _, _ in DEFAULT_PIPELINE_STAGES}
    if payload.pipeline_stage not in valid_keys:
        raise HTTPException(status_code=400, detail=f"Invalid pipeline stage '{payload.pipeline_stage}'")

    res = await db.execute(
        select(Lead, Company)
        .join(Company, Company.id == Lead.company_id)
        .where(
            Lead.id == lead_id,
            Lead.team_id == ctx.team.id,
            Lead.is_deleted.is_(False),
            Company.is_deleted.is_(False),
        )
    )
    row = res.first()
    if row is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead, company = row

    prev_stage = lead.pipeline_stage
    lead.pipeline_stage = payload.pipeline_stage
    if payload.pipeline_stage == "disqualified":
        lead.disqualification_reason = payload.disqualification_reason or "Disqualified in pipeline"
        company.qualification_status = "disqualified"
    elif payload.pipeline_stage == "qualified":
        company.qualification_status = "qualified"

    if payload.deal_value_usd is not None:
        deal_res = await db.execute(select(Deal).where(Deal.lead_id == lead.id))
        deal = deal_res.scalar_one_or_none()
        if deal is None:
            deal = Deal(
                team_id=ctx.team.id,
                lead_id=lead.id,
                company_id=company.id,
                owner_user_id=ctx.user.id,
                title=f"{company.name} — RamAIn Automation",
                stage=payload.pipeline_stage,
                value_usd=payload.deal_value_usd,
                status="won" if payload.pipeline_stage == "won" else ("lost" if payload.pipeline_stage == "lost" else "open"),
            )
            db.add(deal)
        else:
            deal.value_usd = payload.deal_value_usd
            deal.stage = payload.pipeline_stage
            deal.status = "won" if payload.pipeline_stage == "won" else ("lost" if payload.pipeline_stage == "lost" else "open")

    db.add(
        OutreachActivity(
            team_id=ctx.team.id,
            lead_id=lead.id,
            company_id=company.id,
            actor_user_id=ctx.user.id,
            activity_type="stage_changed",
            channel="crm",
            summary=f"Pipeline stage moved from '{prev_stage}' to '{payload.pipeline_stage}'.",
            occurred_at=datetime.now(timezone.utc),
        )
    )
    if payload.pipeline_stage == "meeting_scheduled" and prev_stage != "meeting_scheduled":
        await emit_lifecycle_event(
            db=db,
            team_id=ctx.team.id,
            event_name="meeting_booked",
            entity_type="lead",
            entity_id=str(lead.id),
            payload={"lead_id": str(lead.id), "company_id": str(company.id), "previous_stage": prev_stage},
            actor_user_id=ctx.user.id,
            notify_title="Meeting Scheduled",
            notify_message=f"{company.name} moved to Meeting Scheduled.",
        )
    await db.commit()
    return {"lead_id": str(lead.id), "pipeline_stage": lead.pipeline_stage}


@router.get("/pipeline/deals", response_model=List[DealResponse])
async def list_deals(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Deal).where(Deal.team_id == ctx.team.id).order_by(Deal.created_at.desc())
    )
    return list(res.scalars().all())


@router.post("/pipeline/deals", response_model=DealResponse, status_code=201)
async def create_deal(
    payload: DealCreate,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    lead = (
        await db.execute(select(Lead).where(Lead.id == payload.lead_id, Lead.team_id == ctx.team.id))
    ).scalar_one_or_none()
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")

    deal = Deal(
        team_id=ctx.team.id,
        lead_id=lead.id,
        company_id=lead.company_id,
        owner_user_id=ctx.user.id,
        title=payload.title,
        stage=payload.stage,
        value_usd=payload.value_usd,
    )
    db.add(deal)
    await db.commit()
    await db.refresh(deal)
    return deal


@router.get("/tasks", response_model=List[TaskResponse])
async def list_tasks(
    status: Optional[str] = None,
    lead_id: Optional[uuid.UUID] = None,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Task).where(Task.team_id == ctx.team.id)
    if status:
        stmt = stmt.where(Task.status == status)
    if lead_id:
        stmt = stmt.where(Task.lead_id == lead_id)
    stmt = stmt.order_by(Task.created_at.desc()).limit(100)
    return list((await db.execute(stmt)).scalars().all())


@router.post("/tasks", response_model=TaskResponse, status_code=201)
async def create_task(
    payload: TaskCreate,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    if payload.lead_id is not None:
        lead_ok = (
            await db.execute(select(Lead.id).where(Lead.id == payload.lead_id, Lead.team_id == ctx.team.id, Lead.is_deleted.is_(False)))
        ).scalar_one_or_none()
        if lead_ok is None:
            raise HTTPException(status_code=404, detail="Lead not found in workspace")
    if payload.company_id is not None:
        comp_ok = (
            await db.execute(
                select(Company.id).where(Company.id == payload.company_id, Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
            )
        ).scalar_one_or_none()
        if comp_ok is None:
            raise HTTPException(status_code=404, detail="Company not found in workspace")
    task = Task(
        team_id=ctx.team.id,
        lead_id=payload.lead_id,
        company_id=payload.company_id,
        assigned_to=ctx.user.id,
        title=payload.title,
        description=payload.description,
        task_type=payload.task_type,
        due_at=payload.due_at,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return task


@router.post("/tasks/{task_id}/complete", response_model=TaskResponse)
async def complete_task(
    task_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    task = (await db.execute(select(Task).where(Task.id == task_id, Task.team_id == ctx.team.id))).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    task.status = "completed"
    task.completed_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(task)
    return task


@router.get("/notes", response_model=List[NoteResponse])
async def list_notes(
    company_id: Optional[uuid.UUID] = None,
    lead_id: Optional[uuid.UUID] = None,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Note).where(Note.team_id == ctx.team.id)
    if company_id:
        stmt = stmt.where(Note.company_id == company_id)
    if lead_id:
        stmt = stmt.where(Note.lead_id == lead_id)
    stmt = stmt.order_by(Note.created_at.desc()).limit(100)
    return list((await db.execute(stmt)).scalars().all())


@router.post("/notes", response_model=NoteResponse, status_code=201)
async def create_note(
    payload: NoteCreate,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    if payload.lead_id is not None:
        lead_ok = (
            await db.execute(select(Lead.id).where(Lead.id == payload.lead_id, Lead.team_id == ctx.team.id, Lead.is_deleted.is_(False)))
        ).scalar_one_or_none()
        if lead_ok is None:
            raise HTTPException(status_code=404, detail="Lead not found in workspace")
    if payload.company_id is not None:
        comp_ok = (
            await db.execute(
                select(Company.id).where(Company.id == payload.company_id, Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
            )
        ).scalar_one_or_none()
        if comp_ok is None:
            raise HTTPException(status_code=404, detail="Company not found in workspace")
    note = Note(
        team_id=ctx.team.id,
        lead_id=payload.lead_id,
        company_id=payload.company_id,
        author_user_id=ctx.user.id,
        content=payload.content,
    )
    db.add(note)
    await db.commit()
    await db.refresh(note)
    return note
