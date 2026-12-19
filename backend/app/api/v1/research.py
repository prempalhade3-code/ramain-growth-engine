"""Public website research jobs, observed evidence store, and operational signal routes."""

import csv
import hashlib
import io
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_context, require_roles
from app.core.url_safety import sanitize_csv_cell, validate_public_http_url
from app.db.session import get_db
from app.models.auth import ScoringConfig
from app.models.company import Company, CompanySource, Evidence, OperationalSignal, ResearchJob
from app.schemas.company import (
    BatchResearchRequest,
    EvidenceResponse,
    ManualEvidenceCreate,
    OperationalSignalResponse,
    ResearchJobResponse,
    ResearchScoreOverrideRequest,
    ResearchWeightsSchema,
)
from app.services.discovery import compute_company_completeness
from app.services.events import emit_lifecycle_event
from app.services.job_worker import enqueue_research_job
from app.services.research import analyze_sentences_for_signals, run_company_research
from app.services.research_intelligence import DEFAULT_RESEARCH_WEIGHTS, compute_research_fit_tier
from app.services.scoring import recalculate_lead_score

router = APIRouter(tags=["Research & Evidence"])


@router.post("/research/companies/{company_id}/run", response_model=ResearchJobResponse)
async def trigger_company_research(
    company_id: uuid.UUID,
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

    if sync:
        job = ResearchJob(
            team_id=ctx.team.id,
            company_id=company.id,
            triggered_by=ctx.user.id,
            status="running",
            attempts=1,
            max_attempts=3,
            progress_pct=0,
            current_step="Running synchronously",
        )
        db.add(job)
        company.research_status = "running"
        await db.commit()
        await db.refresh(job)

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

    # Durable DB-backed job queue (deduplicates active queued/running job per company)
    job, _created = await enqueue_research_job(
        db=db,
        team_id=ctx.team.id,
        company=company,
        actor_user_id=ctx.user.id,
    )
    await db.commit()
    await db.refresh(job)
    return job


@router.post("/research/jobs/{job_id}/cancel", response_model=ResearchJobResponse)
async def cancel_research_job(
    job_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    job = (
        await db.execute(select(ResearchJob).where(ResearchJob.id == job_id, ResearchJob.team_id == ctx.team.id))
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Research job not found")
    if job.status in {"completed", "failed", "cancelled"}:
        raise HTTPException(status_code=409, detail=f"Job is already {job.status}")
    job.cancelled_at = datetime.now(timezone.utc)
    if job.status == "queued":
        job.status = "cancelled"
        job.current_step = "Cancelled by user"
        job.completed_at = datetime.now(timezone.utc)
        comp = (
            await db.execute(select(Company).where(Company.id == job.company_id, Company.team_id == ctx.team.id))
        ).scalar_one_or_none()
        if comp is not None and comp.research_status == "queued":
            comp.research_status = "pending"
    else:
        job.current_step = "Cancelling..."
    await db.commit()
    await db.refresh(job)
    return job


@router.post("/research/jobs/{job_id}/retry", response_model=ResearchJobResponse)
async def retry_research_job(
    job_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    job = (
        await db.execute(select(ResearchJob).where(ResearchJob.id == job_id, ResearchJob.team_id == ctx.team.id))
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Research job not found")
    if job.status not in {"failed", "cancelled"}:
        raise HTTPException(status_code=409, detail=f"Only failed or cancelled jobs can be retried (currently {job.status})")
    job.status = "queued"
    job.attempts = 0
    job.progress_pct = 0
    job.error_message = None
    job.next_retry_at = None
    job.cancelled_at = None
    job.completed_at = None
    job.current_step = "Queued for retry"
    comp = (
        await db.execute(select(Company).where(Company.id == job.company_id, Company.team_id == ctx.team.id))
    ).scalar_one_or_none()
    if comp is not None:
        comp.research_status = "queued"
    await db.commit()
    await db.refresh(job)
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
            verification_status="verified",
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


@router.get("/research/overview")
async def research_overview(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    """Real database overview metrics for the Step 2 Research Workspace."""
    team_id = ctx.team.id
    companies = (
        await db.execute(select(Company).where(Company.team_id == team_id, Company.is_deleted.is_(False)))
    ).scalars().all()
    ev_rows = (
        await db.execute(
            select(Evidence.company_id, Evidence.evidence_level, Evidence.is_contradictory).where(Evidence.team_id == team_id)
        )
    ).all()
    sig_company_ids = set(
        (await db.execute(select(OperationalSignal.company_id).where(OperationalSignal.team_id == team_id))).scalars().all()
    )

    direct_by_c: set[uuid.UUID] = set()
    indirect_by_c: set[uuid.UUID] = set()
    for cid, lvl, is_contra in ev_rows:
        if is_contra:
            continue
        if lvl == "DIRECT":
            direct_by_c.add(cid)
        elif lvl == "INDIRECT":
            indirect_by_c.add(cid)

    total = len(companies)
    eligible = sum(1 for c in companies if c.website and not c.domain.startswith("unverified:"))
    researched = sum(1 for c in companies if c.research_status in {"completed", "insufficient_information", "needs_manual_verification"})
    in_progress = sum(1 for c in companies if c.research_status in {"queued", "in_progress", "running"})
    insufficient = sum(1 for c in companies if c.research_status == "insufficient_information")
    needs_manual = sum(1 for c in companies if c.research_status == "needs_manual_verification")
    failed = sum(1 for c in companies if c.research_status == "failed")
    strong_fit = sum(1 for c in companies if c.research_fit_tier == "strong_fit")
    potential_fit = sum(1 for c in companies if c.research_fit_tier == "potential_fit")
    weak_fit = sum(1 for c in companies if c.research_fit_tier == "weak_fit")
    indirect_only = len(indirect_by_c - direct_by_c)
    hypotheses_only = len(sig_company_ids - direct_by_c - indirect_by_c)

    return {
        "total_companies": total,
        "eligible_for_crawl": eligible,
        "companies_researched": researched,
        "research_in_progress": in_progress,
        "with_direct_evidence": len(direct_by_c),
        "indirect_evidence_only": indirect_only,
        "hypotheses_only": hypotheses_only,
        "insufficient_information": insufficient,
        "needs_manual_verification": needs_manual,
        "failed": failed,
        "strong_research_fit": strong_fit,
        "potential_research_fit": potential_fit,
        "weak_research_fit": weak_fit,
    }


@router.get("/research/companies")
async def list_research_companies(
    search: Optional[str] = None,
    insurance_category: Optional[str] = None,
    research_status: Optional[str] = None,
    fit_tier: Optional[str] = None,
    evidence_strength: Optional[str] = Query(default=None, pattern="^(direct|indirect|none)$"),
    completeness: Optional[str] = Query(default=None, pattern="^(complete|incomplete)$"),
    min_score: Optional[int] = Query(default=None, ge=0, le=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    team_id = ctx.team.id
    stmt = select(Company).where(Company.team_id == team_id, Company.is_deleted.is_(False))
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(Company.name.ilike(like), Company.domain.ilike(like)))
    if insurance_category:
        stmt = stmt.where(Company.insurance_category == insurance_category)
    if research_status:
        stmt = stmt.where(Company.research_status == research_status)
    if fit_tier:
        stmt = stmt.where(Company.research_fit_tier == fit_tier)
    if min_score is not None:
        stmt = stmt.where(Company.research_score >= min_score)

    companies = (await db.execute(stmt.order_by(Company.research_score.desc().nulls_last(), Company.name.asc()))).scalars().all()
    if not companies:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    cids = [c.id for c in companies]
    ev_rows = (
        await db.execute(
            select(Evidence.company_id, Evidence.evidence_level, Evidence.is_contradictory).where(
                Evidence.team_id == team_id, Evidence.company_id.in_(cids)
            )
        )
    ).all()
    wf_rows = (
        await db.execute(
            select(OperationalSignal.company_id, OperationalSignal.workflow_name).where(
                OperationalSignal.team_id == team_id, OperationalSignal.company_id.in_(cids)
            )
        )
    ).all()

    direct_counts: Dict[uuid.UUID, int] = {}
    indirect_counts: Dict[uuid.UUID, int] = {}
    for cid, lvl, is_contra in ev_rows:
        if is_contra:
            continue
        if lvl == "DIRECT":
            direct_counts[cid] = direct_counts.get(cid, 0) + 1
        else:
            indirect_counts[cid] = indirect_counts.get(cid, 0) + 1

    workflows_by_c: Dict[uuid.UUID, set[str]] = {}
    for cid, wfn in wf_rows:
        if wfn:
            workflows_by_c.setdefault(cid, set()).add(wfn)

    items = []
    for c in companies:
        d_cnt = direct_counts.get(c.id, 0)
        i_cnt = indirect_counts.get(c.id, 0)
        if evidence_strength == "direct" and d_cnt == 0:
            continue
        if evidence_strength == "indirect" and (d_cnt > 0 or i_cnt == 0):
            continue
        if evidence_strength == "none" and (d_cnt > 0 or i_cnt > 0):
            continue
        is_inc, missing_fields = compute_company_completeness(c)
        if completeness == "complete" and is_inc:
            continue
        if completeness == "incomplete" and not is_inc:
            continue

        items.append(
            {
                "id": str(c.id),
                "name": c.name,
                "website": c.website,
                "domain": c.domain,
                "insurance_category": c.insurance_category,
                "location": c.location,
                "research_status": c.research_status,
                "research_score": c.research_score,
                "research_fit_tier": c.research_fit_tier,
                "research_confidence": c.research_confidence,
                "research_score_override": c.research_score_override,
                "direct_evidence_count": d_cnt,
                "indirect_evidence_count": i_cnt,
                "evidence_count": d_cnt + i_cnt,
                "workflow_count": len(workflows_by_c.get(c.id, set())),
                "workflows": sorted(workflows_by_c.get(c.id, set())),
                "is_incomplete": is_inc,
                "missing_fields": missing_fields,
                "last_researched_at": c.last_researched_at.isoformat() if c.last_researched_at else None,
            }
        )

    total = len(items)
    start = (page - 1) * page_size
    return {"items": items[start : start + page_size], "total": total, "page": page, "page_size": page_size}


@router.get("/research/companies/{company_id}/profile")
async def get_company_research_profile(
    company_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    c = (
        await db.execute(
            select(Company).where(Company.id == company_id, Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if c is None:
        raise HTTPException(status_code=404, detail="Company not found")

    sources = (
        await db.execute(select(CompanySource).where(CompanySource.company_id == c.id, CompanySource.team_id == ctx.team.id))
    ).scalars().all()
    evidence = (
        await db.execute(
            select(Evidence)
            .where(Evidence.company_id == c.id, Evidence.team_id == ctx.team.id)
            .order_by(Evidence.observed_at.desc())
        )
    ).scalars().all()
    signals = (
        await db.execute(
            select(OperationalSignal)
            .where(OperationalSignal.company_id == c.id, OperationalSignal.team_id == ctx.team.id)
            .order_by(OperationalSignal.confidence_score.desc())
        )
    ).scalars().all()
    jobs = (
        await db.execute(
            select(ResearchJob)
            .where(ResearchJob.company_id == c.id, ResearchJob.team_id == ctx.team.id)
            .order_by(ResearchJob.created_at.desc())
            .limit(10)
        )
    ).scalars().all()

    return {
        "company_id": str(c.id),
        "research_status": c.research_status,
        "research_score": c.research_score,
        "research_fit_tier": c.research_fit_tier,
        "research_confidence": c.research_confidence,
        "research_score_breakdown": c.research_score_breakdown,
        "research_score_override": c.research_score_override,
        "research_score_override_reason": c.research_score_override_reason,
        "research_conclusion": c.research_conclusion,
        "last_researched_at": c.last_researched_at.isoformat() if c.last_researched_at else None,
        "profile": c.research_profile_json,
        "sources": [{"id": str(s.id), "source_type": s.source_type, "url": s.url, "title": s.title} for s in sources],
        "evidence": [EvidenceResponse.model_validate(e).model_dump() for e in evidence],
        "workflows": [OperationalSignalResponse.model_validate(s).model_dump() for s in signals],
        "jobs": [ResearchJobResponse.model_validate(j).model_dump() for j in jobs],
    }


@router.post("/research/batch")
async def batch_enqueue_research(
    payload: BatchResearchRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    """Queue durable research jobs for selected, all eligible, failed, or outdated companies."""
    stmt = select(Company).where(Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
    if payload.mode == "selected":
        if not payload.company_ids:
            raise HTTPException(status_code=400, detail="company_ids is required when mode='selected'")
        stmt = stmt.where(Company.id.in_(payload.company_ids))
    elif payload.mode == "all_eligible":
        stmt = stmt.where(
            Company.research_status.in_(["pending", "not_researched"]),
        )
    elif payload.mode == "retry_failed":
        stmt = stmt.where(Company.research_status == "failed")
    elif payload.mode == "refresh_outdated":
        cutoff = datetime.now(timezone.utc) - timedelta(days=payload.stale_days)
        stmt = stmt.where(or_(Company.last_researched_at.is_(None), Company.last_researched_at <= cutoff))

    targets = (await db.execute(stmt.limit(payload.limit))).scalars().all()
    queued = 0
    already_active = 0
    job_ids: List[str] = []
    for comp in targets:
        job, created = await enqueue_research_job(db=db, team_id=ctx.team.id, company=comp, actor_user_id=ctx.user.id)
        job_ids.append(str(job.id))
        if created:
            queued += 1
        else:
            already_active += 1

    await db.commit()
    return {
        "mode": payload.mode,
        "matched_companies": len(targets),
        "jobs_queued": queued,
        "already_active": already_active,
        "job_ids": job_ids,
    }


@router.post("/research/companies/{company_id}/score-override")
async def override_research_score(
    company_id: uuid.UUID,
    payload: ResearchScoreOverrideRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead"])),
    db: AsyncSession = Depends(get_db),
):
    c = (
        await db.execute(
            select(Company).where(Company.id == company_id, Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if c is None:
        raise HTTPException(status_code=404, detail="Company not found")
    c.research_score = payload.score
    c.research_fit_tier = compute_research_fit_tier(payload.score)
    c.research_score_override = True
    c.research_score_override_reason = payload.reason
    await db.commit()
    return {
        "company_id": str(c.id),
        "research_score": c.research_score,
        "research_fit_tier": c.research_fit_tier,
        "override_reason": c.research_score_override_reason,
    }


@router.get("/research/config/weights", response_model=ResearchWeightsSchema)
async def get_research_weights(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    cfg = (await db.execute(select(ScoringConfig).where(ScoringConfig.team_id == ctx.team.id))).scalar_one_or_none()
    w = {**DEFAULT_RESEARCH_WEIGHTS, **(cfg.research_weights if (cfg and cfg.research_weights) else {})}
    return ResearchWeightsSchema(**w)


@router.put("/research/config/weights", response_model=ResearchWeightsSchema)
async def update_research_weights(
    payload: ResearchWeightsSchema,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead"])),
    db: AsyncSession = Depends(get_db),
):
    total = (
        payload.workflow_relevance
        + payload.evidence_strength
        + payload.capability_fit
        + payload.complexity_scale
        + payload.tech_friction
    )
    if total != 100:
        raise HTTPException(status_code=400, detail=f"Research scoring weights must sum to 100 (got {total})")
    cfg = (await db.execute(select(ScoringConfig).where(ScoringConfig.team_id == ctx.team.id))).scalar_one_or_none()
    if cfg is None:
        cfg = ScoringConfig(team_id=ctx.team.id)
        db.add(cfg)
    cfg.research_weights = payload.model_dump()
    await db.commit()
    return payload


@router.get("/research/export.csv")
async def export_research_csv(
    insurance_category: Optional[str] = None,
    research_status: Optional[str] = None,
    fit_tier: Optional[str] = None,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    team_id = ctx.team.id
    stmt = select(Company).where(Company.team_id == team_id, Company.is_deleted.is_(False))
    if insurance_category:
        stmt = stmt.where(Company.insurance_category == insurance_category)
    if research_status:
        stmt = stmt.where(Company.research_status == research_status)
    if fit_tier:
        stmt = stmt.where(Company.research_fit_tier == fit_tier)
    companies = (await db.execute(stmt.order_by(Company.research_score.desc().nulls_last(), Company.name.asc()))).scalars().all()

    ev_rows = (
        await db.execute(
            select(Evidence.company_id, Evidence.evidence_level, Evidence.is_contradictory, Evidence.source_url).where(
                Evidence.team_id == team_id
            )
        )
    ).all()
    sig_rows = (
        await db.execute(
            select(OperationalSignal.company_id, OperationalSignal.workflow_name).where(OperationalSignal.team_id == team_id)
        )
    ).all()

    ev_by_c: Dict[uuid.UUID, Dict[str, object]] = {}
    for cid, lvl, contra, url in ev_rows:
        bucket = ev_by_c.setdefault(cid, {"direct": 0, "indirect": 0, "contra": 0, "urls": set()})
        if contra:
            bucket["contra"] = int(bucket["contra"]) + 1
        elif lvl == "DIRECT":
            bucket["direct"] = int(bucket["direct"]) + 1
        else:
            bucket["indirect"] = int(bucket["indirect"]) + 1
        if url:
            bucket["urls"].add(url)  # type: ignore[union-attr]

    wf_by_c: Dict[uuid.UUID, set[str]] = {}
    for cid, wfn in sig_rows:
        if wfn:
            wf_by_c.setdefault(cid, set()).add(wfn)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "company_name",
            "website",
            "insurance_category",
            "location",
            "research_status",
            "research_score",
            "research_fit_tier",
            "research_confidence",
            "direct_evidence",
            "indirect_evidence",
            "contradictory_evidence",
            "identified_workflows",
            "research_conclusion",
            "source_urls",
            "last_researched_at",
        ]
    )
    for c in companies:
        eb = ev_by_c.get(c.id, {"direct": 0, "indirect": 0, "contra": 0, "urls": set()})
        urls_str = " | ".join(sorted(eb["urls"]))[:1000]  # type: ignore[arg-type]
        wf_str = "; ".join(sorted(wf_by_c.get(c.id, set())))
        writer.writerow(
            [
                sanitize_csv_cell(v)
                for v in [
                    c.name,
                    c.website,
                    c.insurance_category or "",
                    c.location or "",
                    c.research_status,
                    "" if c.research_score is None else c.research_score,
                    c.research_fit_tier or "",
                    c.research_confidence or "",
                    eb["direct"],
                    eb["indirect"],
                    eb["contra"],
                    wf_str,
                    c.research_conclusion or "",
                    urls_str,
                    c.last_researched_at.isoformat() if c.last_researched_at else "",
                ]
            ]
        )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=ramain_research_results.csv"},
    )
