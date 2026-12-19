"""Public website research jobs, observed evidence store, and operational signal routes."""

import hashlib
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_context, require_roles
from app.core.url_safety import validate_public_http_url
from app.db.session import AsyncSessionLocal, get_db
from app.models.company import Company, Evidence, OperationalSignal, ResearchJob
from app.schemas.company import (
    EvidenceResponse,
    ManualEvidenceCreate,
    OperationalSignalResponse,
    ResearchJobResponse,
)
from app.services.events import emit_lifecycle_event
from app.services.research import analyze_sentences_for_signals, run_company_research
from app.services.scoring import recalculate_lead_score

router = APIRouter(tags=["Research & Evidence"])


async def _run_research_bg(team_id: uuid.UUID, company_id: uuid.UUID, actor_id: uuid.UUID, job_id: uuid.UUID) -> None:
    async with AsyncSessionLocal() as session:
        job = await run_company_research(
            db=session,
            team_id=team_id,
            company_id=company_id,
            actor_user_id=actor_id,
            job_id=job_id,
        )
        await emit_lifecycle_event(
            db=session,
            team_id=team_id,
            event_name="company_research_completed",
            entity_type="company",
            entity_id=str(company_id),
            payload={
                "company_id": str(company_id),
                "job_id": str(job.id),
                "status": job.status,
                "signals_found": job.signals_found,
            },
            actor_user_id=actor_id,
        )
        await session.commit()


@router.post("/research/companies/{company_id}/run", response_model=ResearchJobResponse)
async def trigger_company_research(
    company_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False, description="Run synchronously when true (useful in tests/CLI)"),
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    comp_res = await db.execute(
        select(Company).where(Company.id == company_id, Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
    )
    company = comp_res.scalar_one_or_none()
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    job = ResearchJob(
        team_id=ctx.team.id,
        company_id=company.id,
        triggered_by=ctx.user.id,
        status="queued",
    )
    db.add(job)
    company.research_status = "running" if sync else "queued"
    await db.commit()
    await db.refresh(job)

    if sync:
        job = await run_company_research(
            db=db,
            team_id=ctx.team.id,
            company_id=company.id,
            actor_user_id=ctx.user.id,
            job_id=job.id,
        )
        await emit_lifecycle_event(
            db=db,
            team_id=ctx.team.id,
            event_name="company_research_completed",
            entity_type="company",
            entity_id=str(company.id),
            payload={"company_id": str(company.id), "status": job.status, "signals_found": job.signals_found},
            actor_user_id=ctx.user.id,
        )
        await db.commit()
        await db.refresh(job)
        return job

    background_tasks.add_task(_run_research_bg, ctx.team.id, company.id, ctx.user.id, job.id)
    return job


@router.get("/research/jobs", response_model=List[ResearchJobResponse])
async def list_research_jobs(
    company_id: Optional[uuid.UUID] = None,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ResearchJob).where(ResearchJob.team_id == ctx.team.id)
    if company_id:
        stmt = stmt.where(ResearchJob.company_id == company_id)
    stmt = stmt.order_by(ResearchJob.created_at.desc()).limit(50)
    return list((await db.execute(stmt)).scalars().all())


@router.get("/research/jobs/{job_id}", response_model=ResearchJobResponse)
async def get_research_job(
    job_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ResearchJob).where(ResearchJob.id == job_id, ResearchJob.team_id == ctx.team.id)
    )
    job = res.scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Research job not found")
    return job


@router.get("/evidence", response_model=List[EvidenceResponse])
async def list_evidence(
    company_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Evidence)
        .where(Evidence.team_id == ctx.team.id, Evidence.company_id == company_id)
        .order_by(Evidence.observed_at.desc())
    )
    return list(res.scalars().all())


@router.post("/evidence/companies/{company_id}", response_model=EvidenceResponse, status_code=201)
async def add_manual_evidence(
    company_id: uuid.UUID,
    payload: ManualEvidenceCreate,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    comp_res = await db.execute(
        select(Company).where(Company.id == company_id, Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
    )
    company = comp_res.scalar_one_or_none()
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    try:
        validate_public_http_url(payload.source_url, allow_localhost=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = datetime.now(timezone.utc)
    content_hash = hashlib.sha256(f"{company.id}:{payload.excerpt}".encode("utf-8")).hexdigest()
    existing_ev = (
        await db.execute(
            select(Evidence).where(Evidence.company_id == company.id, Evidence.content_hash == content_hash)
        )
    ).scalar_one_or_none()
    if existing_ev is not None:
        ev = existing_ev
    else:
        ev = Evidence(
            team_id=ctx.team.id,
            company_id=company.id,
            source_url=payload.source_url,
            page_type=payload.page_type,
            observed_fact=payload.observed_fact,
            excerpt=payload.excerpt,
            extraction_method="manual_entry",
            content_hash=content_hash,
            observed_at=now,
        )
        db.add(ev)
        await db.flush()

    if payload.reanalyze_signals:
        matched = analyze_sentences_for_signals([payload.excerpt], payload.source_url, payload.page_type)
        for item in matched:
            sig_cat = str(item["signal_category"])
            existing_sig = (
                await db.execute(
                    select(OperationalSignal.id).where(
                        OperationalSignal.company_id == company.id,
                        OperationalSignal.evidence_id == ev.id,
                        OperationalSignal.signal_category == sig_cat,
                    )
                )
            ).scalar_one_or_none()
            if existing_sig is None:
                db.add(
                    OperationalSignal(
                        team_id=ctx.team.id,
                        company_id=company.id,
                        evidence_id=ev.id,
                        signal_category=sig_cat,
                        possible_problem=str(item["possible_problem"]),
                        ramain_use_case=str(item["ramain_use_case"]),
                        confidence_level=str(item["confidence_level"]),
                        confidence_score=float(item["confidence_score"]),
                        analysis_method="deterministic_pattern",
                        missing_information=str(item["missing_information"]),
                        analyzed_at=now,
                    )
                )
        if company.research_status == "pending":
            company.research_status = "completed"
        await recalculate_lead_score(db=db, team_id=ctx.team.id, company_id=company.id, actor_user_id=ctx.user.id)

    await db.commit()
    await db.refresh(ev)
    return ev


@router.get("/signals", response_model=List[OperationalSignalResponse])
async def list_signals(
    company_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(OperationalSignal)
        .where(OperationalSignal.team_id == ctx.team.id, OperationalSignal.company_id == company_id)
        .order_by(OperationalSignal.confidence_score.desc())
    )
    return list(res.scalars().all())


@router.patch("/signals/{signal_id}/verify", response_model=OperationalSignalResponse)
async def verify_signal(
    signal_id: uuid.UUID,
    verified: bool = True,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(OperationalSignal).where(OperationalSignal.id == signal_id, OperationalSignal.team_id == ctx.team.id)
    )
    signal = res.scalar_one_or_none()
    if signal is None:
        raise HTTPException(status_code=404, detail="Operational signal not found")
    signal.is_verified_by_human = verified
    await db.commit()
    await db.refresh(signal)
    return signal
