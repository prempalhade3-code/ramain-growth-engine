"""Durable database-backed background worker for research jobs.

Features:
- Persists all queued/running jobs in `research_jobs` (survives backend restarts).
- Recovers orphaned `running` jobs back to `queued` on startup.
- Prevents duplicate active (`queued`/`running`) jobs for the same company.
- Retries transient failures with exponential backoff up to `max_attempts`,
  while skipping retries for permanent access errors (403, robots.txt, SSRF).
- Supports cooperative cancellation via `cancelled_at`.
"""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.models.company import Company, ResearchJob
from app.services.events import emit_lifecycle_event
from app.services.research import run_company_research

logger = get_logger(__name__)

NON_RETRYABLE_MARKERS = (
    "robots.txt",
    "access restricted",
    "http 401",
    "http 403",
    "private",
    "linkedin",
    "invalid url",
    "not permitted",
    "loopback",
)


def is_retryable_error(error_message: Optional[str]) -> bool:
    if not error_message:
        return False
    low = error_message.lower()
    return not any(marker in low for marker in NON_RETRYABLE_MARKERS)


async def enqueue_research_job(
    db: AsyncSession,
    team_id: uuid.UUID,
    company: Company,
    actor_user_id: Optional[uuid.UUID] = None,
) -> Tuple[ResearchJob, bool]:
    """Create a queued durable ResearchJob unless an active job already exists for the company."""
    existing = (
        await db.execute(
            select(ResearchJob)
            .where(
                ResearchJob.team_id == team_id,
                ResearchJob.company_id == company.id,
                ResearchJob.status.in_(["queued", "running"]),
            )
            .order_by(ResearchJob.created_at.desc())
        )
    ).scalars().first()
    if existing is not None:
        return existing, False

    job = ResearchJob(
        team_id=team_id,
        company_id=company.id,
        triggered_by=actor_user_id,
        status="queued",
        attempts=0,
        max_attempts=3,
        progress_pct=0,
        current_step="Queued",
    )
    db.add(job)
    company.research_status = "queued"
    await db.flush()
    return job, True


async def recover_stale_jobs() -> int:
    """Re-queue any jobs left in `running` state when the process last stopped."""
    async with AsyncSessionLocal() as session:
        rows = (
            await session.execute(
                select(ResearchJob).where(ResearchJob.status == "running")
            )
        ).scalars().all()
        recovered = 0
        for job in rows:
            if job.cancelled_at is not None:
                job.status = "cancelled"
                job.current_step = "Cancelled"
                continue
            if job.attempts < job.max_attempts:
                job.status = "queued"
                job.current_step = "Recovered after restart"
                job.next_retry_at = datetime.now(timezone.utc)
                recovered += 1
            else:
                job.status = "failed"
                job.current_step = "Failed (max attempts reached before restart)"
                job.error_message = job.error_message or "Worker restarted after max retry attempts."
                job.completed_at = datetime.now(timezone.utc)
        if rows:
            await session.commit()
        return recovered


async def process_one_queued_job() -> bool:
    """Claim and process a single eligible queued research job; returns True if work ran."""
    now = datetime.now(timezone.utc)
    job_id: Optional[uuid.UUID] = None
    team_id: Optional[uuid.UUID] = None
    company_id: Optional[uuid.UUID] = None
    actor_user_id: Optional[uuid.UUID] = None

    async with AsyncSessionLocal() as session:
        stmt = (
            select(ResearchJob)
            .where(
                ResearchJob.status == "queued",
                ResearchJob.cancelled_at.is_(None),
                or_(ResearchJob.next_retry_at.is_(None), ResearchJob.next_retry_at <= now),
            )
            .order_by(ResearchJob.created_at.asc())
            .limit(1)
        )
        job = (await session.execute(stmt)).scalar_one_or_none()
        if job is None:
            return False

        job.status = "running"
        job.attempts = (job.attempts or 0) + 1
        job.started_at = job.started_at or now
        job.current_step = f"Starting attempt {job.attempts}/{job.max_attempts}"
        job_id = job.id
        team_id = job.team_id
        company_id = job.company_id
        actor_user_id = job.triggered_by
        await session.commit()

    async with AsyncSessionLocal() as session:
        job = await run_company_research(
            db=session,
            team_id=team_id,
            company_id=company_id,
            actor_user_id=actor_user_id,
            job_id=job_id,
        )
        if job.status == "failed" and is_retryable_error(job.error_message) and job.attempts < job.max_attempts:
            backoff_seconds = 10 * (2 ** max(0, job.attempts - 1))
            job.status = "queued"
            job.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=backoff_seconds)
            job.completed_at = None
            job.current_step = f"Retry scheduled in {backoff_seconds}s"
            comp = (
                await session.execute(select(Company).where(Company.id == company_id, Company.team_id == team_id))
            ).scalar_one_or_none()
            if comp is not None:
                comp.research_status = "queued"
        elif job.status in {"completed", "failed"}:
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
                actor_user_id=actor_user_id,
            )
        await session.commit()
    return True


async def run_worker_loop(stop_event: asyncio.Event) -> None:
    """Continuously poll for durable research jobs until stop_event is set."""
    settings = get_settings()
    try:
        recovered = await recover_stale_jobs()
        if recovered:
            logger.info(f"Recovered {recovered} stale research job(s) back to queued state")
    except Exception as exc:
        logger.warning(f"Stale job recovery skipped: {exc}")

    poll_seconds = max(1, int(settings.research_worker_poll_seconds))
    while not stop_event.is_set():
        did_work = False
        try:
            did_work = await process_one_queued_job()
        except Exception as exc:
            logger.warning(f"Research worker tick error: {exc}")
        if not did_work:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=poll_seconds)
            except asyncio.TimeoutError:
                pass
