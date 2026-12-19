"""Third-party integrations management, sync, credit usage, and webhook routes."""

import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import AuthContext, get_current_context, require_roles
from app.core.security import verify_webhook_signature
from app.db.session import get_db
from app.integrations.apollo.adapter import ApolloAdapter
from app.integrations.clay.adapter import ClayAdapter
from app.integrations.hubspot.adapter import HubSpotAdapter
from app.integrations.n8n.adapter import N8NAdapter
from app.integrations.posthog.adapter import PostHogAdapter
from app.models.company import Company
from app.models.crm import Contact, Lead
from app.models.system import Integration, IntegrationSyncLog, Notification
from app.schemas.integrations import (
    ApolloPeopleSearchRequest,
    ClayWebhookTriggerRequest,
    HubSpotSyncRequest,
    IntegrationResponse,
    IntegrationSyncLogResponse,
    IntegrationTestResponse,
    IntegrationUpdateRequest,
)
from app.services.contacts import create_contact_for_company

router = APIRouter(tags=["Integrations & Webhooks"])


def _adapter_for(provider: str, row: Integration):
    cfg = row.config or {}
    if provider == "apollo":
        return ApolloAdapter()
    if provider == "clay":
        return ClayAdapter(webhook_url=cfg.get("webhook_url") or None)
    if provider == "hubspot":
        return HubSpotAdapter()
    if provider == "n8n":
        return N8NAdapter(webhook_base_url=cfg.get("webhook_base_url") or None)
    if provider == "posthog":
        return PostHogAdapter()
    raise HTTPException(status_code=404, detail=f"Unknown integration provider '{provider}'")


@router.get("/integrations", response_model=List[IntegrationResponse])
async def list_integrations(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Integration).where(Integration.team_id == ctx.team.id))
    return list(res.scalars().all())


@router.patch("/integrations/{provider}", response_model=IntegrationResponse)
async def update_integration(
    provider: str,
    payload: IntegrationUpdateRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead"])),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Integration).where(Integration.team_id == ctx.team.id, Integration.provider == provider)
    )
    row = res.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Integration not found")

    if payload.is_enabled is not None:
        row.is_enabled = payload.is_enabled
    if payload.daily_credit_limit is not None:
        row.daily_credit_limit = payload.daily_credit_limit
    if payload.config is not None:
        merged = dict(row.config or {})
        merged.update(payload.config)
        row.config = merged

    await db.commit()
    await db.refresh(row)
    return row


@router.post("/integrations/{provider}/test", response_model=IntegrationTestResponse)
async def test_integration(
    provider: str,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Integration).where(Integration.team_id == ctx.team.id, Integration.provider == provider)
    )
    row = res.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Integration not found")

    adapter = _adapter_for(provider, row)
    result = await adapter.test_connection()
    now = datetime.now(timezone.utc)
    row.status = "connected" if result.ok else "disconnected"
    row.last_error = None if result.ok else result.message
    if result.ok:
        row.last_sync_at = now

    db.add(
        IntegrationSyncLog(
            team_id=ctx.team.id,
            provider=provider,
            operation="test_connection",
            status="success" if result.ok else "error",
            error_message=None if result.ok else result.message,
        )
    )
    await db.commit()
    return IntegrationTestResponse(
        provider=provider,
        ok=result.ok,
        status=row.status,
        message=result.message,
        details=result.details,
    )


@router.get("/integrations/logs", response_model=List[IntegrationSyncLogResponse])
async def list_integration_logs(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(IntegrationSyncLog)
        .where(IntegrationSyncLog.team_id == ctx.team.id)
        .order_by(IntegrationSyncLog.created_at.desc())
        .limit(50)
    )
    return list(res.scalars().all())


@router.post("/integrations/apollo/people-search")
async def apollo_people_search(
    payload: ApolloPeopleSearchRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    comp = (
        await db.execute(
            select(Company).where(Company.id == payload.company_id, Company.team_id == ctx.team.id)
        )
    ).scalar_one_or_none()
    if comp is None:
        raise HTTPException(status_code=404, detail="Company not found")

    apollo_row = (
        await db.execute(
            select(Integration).where(Integration.team_id == ctx.team.id, Integration.provider == "apollo")
        )
    ).scalar_one()

    if apollo_row.daily_credit_limit is not None and apollo_row.credits_used_today >= apollo_row.daily_credit_limit:
        raise HTTPException(status_code=429, detail="Daily Apollo credit limit reached")

    adapter = ApolloAdapter()
    result = await adapter.search_contacts(
        {"domain": comp.domain, "titles": payload.titles, "per_page": payload.per_page}
    )

    apollo_row.credits_used_today += result.credits_consumed
    db.add(
        IntegrationSyncLog(
            team_id=ctx.team.id,
            provider="apollo",
            operation="search_contacts",
            status="success" if result.ok else "error",
            records_processed=len(result.data or []) if isinstance(result.data, list) else 0,
            credits_consumed=result.credits_consumed,
            error_message=None if result.ok else result.message,
        )
    )

    if not result.ok:
        apollo_row.last_error = result.message
        await db.commit()
        raise HTTPException(status_code=400, detail=result.message)

    saved_count = 0
    for person in result.data or []:
        await create_contact_for_company(
            db=db,
            team_id=ctx.team.id,
            company_id=comp.id,
            full_name=person["full_name"],
            job_title=person["job_title"],
            email=person.get("email"),
            public_profile_url=person.get("public_profile_url"),
            apollo_person_id=person.get("apollo_person_id"),
            data_source="apollo",
            verification_status=person.get("verification_status", "unverified"),
            actor_user_id=ctx.user.id,
        )
        saved_count += 1

    apollo_row.last_sync_at = datetime.now(timezone.utc)
    apollo_row.last_error = None
    await db.commit()
    return {"message": result.message, "contacts_saved": saved_count}


@router.post("/integrations/clay/push")
async def push_to_clay_webhook(
    payload: ClayWebhookTriggerRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    clay_row = (
        await db.execute(select(Integration).where(Integration.team_id == ctx.team.id, Integration.provider == "clay"))
    ).scalar_one()
    adapter = ClayAdapter(webhook_url=(clay_row.config or {}).get("webhook_url") or None)

    companies = (
        await db.execute(
            select(Company).where(Company.team_id == ctx.team.id, Company.id.in_(payload.company_ids))
        )
    ).scalars().all()

    sent = 0
    errors: List[str] = []
    for comp in companies:
        res = await adapter.send_to_clay_webhook(
            {
                "team_id": str(ctx.team.id),
                "company_id": str(comp.id),
                "name": comp.name,
                "domain": comp.domain,
                "website": comp.website,
                "industry": comp.industry,
            }
        )
        if res.ok:
            sent += 1
        else:
            errors.append(f"{comp.domain}: {res.message}")

    db.add(
        IntegrationSyncLog(
            team_id=ctx.team.id,
            provider="clay",
            operation="webhook_push",
            status="success" if sent > 0 else "error",
            records_processed=sent,
            error_message="; ".join(errors) if errors else None,
        )
    )
    await db.commit()
    if sent == 0 and errors:
        raise HTTPException(status_code=400, detail=errors[0])
    return {"sent_count": sent, "errors": errors}


@router.get("/integrations/clay/export-csv")
async def export_for_clay_csv(
    min_score: int = 50,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    """Export promising qualified leads for selective manual enrichment in Clay."""
    rows = (
        await db.execute(
            select(Company, Lead)
            .join(Lead, Lead.company_id == Company.id)
            .where(
                Company.team_id == ctx.team.id,
                Company.is_deleted.is_(False),
                Lead.current_score >= min_score,
            )
            .order_by(Lead.current_score.desc())
        )
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["company_id", "name", "domain", "website", "industry", "country", "score", "priority"])
    for comp, lead in rows:
        writer.writerow([str(comp.id), comp.name, comp.domain, comp.website, comp.industry, comp.country, lead.current_score, lead.priority])

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=ramain_clay_enrichment_export.csv"},
    )


@router.post("/integrations/hubspot/sync")
async def sync_to_hubspot(
    payload: HubSpotSyncRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    comp = (
        await db.execute(
            select(Company).where(Company.id == payload.company_id, Company.team_id == ctx.team.id)
        )
    ).scalar_one_or_none()
    if comp is None:
        raise HTTPException(status_code=404, detail="Company not found")

    hs_row = (
        await db.execute(select(Integration).where(Integration.team_id == ctx.team.id, Integration.provider == "hubspot"))
    ).scalar_one()

    adapter = HubSpotAdapter()
    comp_res = await adapter.sync_company(
        {
            "name": comp.name,
            "domain": comp.domain,
            "website": comp.website,
            "industry": comp.industry,
            "country": comp.country,
            "description": comp.description,
            "hubspot_company_id": comp.hubspot_company_id,
        }
    )

    if not comp_res.ok:
        hs_row.last_error = comp_res.message
        db.add(
            IntegrationSyncLog(
                team_id=ctx.team.id,
                provider="hubspot",
                operation="sync_company",
                status="error",
                error_message=comp_res.message,
            )
        )
        await db.commit()
        raise HTTPException(status_code=400, detail=comp_res.message)

    hs_company_id = (comp_res.data or {}).get("hubspot_company_id")
    if hs_company_id:
        comp.hubspot_company_id = hs_company_id

    contacts_synced = 0
    if payload.sync_contacts:
        contacts = (
            await db.execute(
                select(Contact).where(
                    Contact.company_id == comp.id,
                    Contact.team_id == ctx.team.id,
                    Contact.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for c in contacts:
            if not c.email:
                continue
            c_res = await adapter.sync_contact(
                {
                    "full_name": c.full_name,
                    "job_title": c.job_title,
                    "email": c.email,
                    "hubspot_contact_id": c.hubspot_contact_id,
                },
                external_company_id=hs_company_id,
            )
            if c_res.ok and isinstance(c_res.data, dict):
                c.hubspot_contact_id = c_res.data.get("hubspot_contact_id")
                contacts_synced += 1

    hs_row.status = "connected"
    hs_row.last_sync_at = datetime.now(timezone.utc)
    hs_row.last_error = None
    db.add(
        IntegrationSyncLog(
            team_id=ctx.team.id,
            provider="hubspot",
            operation="sync_company_and_contacts",
            status="success",
            records_processed=1 + contacts_synced,
        )
    )
    await db.commit()
    return {
        "message": "Synced with HubSpot CRM",
        "hubspot_company_id": comp.hubspot_company_id,
        "contacts_synced": contacts_synced,
    }


@router.post("/webhooks/clay/{team_id}")
async def receive_clay_webhook(
    team_id: uuid.UUID,
    request: Request,
    x_ramain_signature: str = Header(default=""),
    db: AsyncSession = Depends(get_db),
):
    """Receive enrichment payloads from Clay tables with optional HMAC verification."""
    settings = get_settings()
    raw = await request.body()
    if settings.clay_webhook_secret and not verify_webhook_signature(raw, x_ramain_signature, settings.clay_webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    payload: Dict[str, Any] = await request.json()
    domain = str(payload.get("domain") or payload.get("company_domain") or "").strip().lower().removeprefix("www.")
    if not domain:
        raise HTTPException(status_code=400, detail="Payload missing domain")

    comp = (
        await db.execute(select(Company).where(Company.team_id == team_id, Company.domain == domain))
    ).scalar_one_or_none()
    if comp is None:
        raise HTTPException(status_code=404, detail="Company domain not found")

    if payload.get("description"):
        comp.description = str(payload["description"])
    if payload.get("employee_count"):
        try:
            comp.employee_count = int(payload["employee_count"])
        except (TypeError, ValueError):
            pass
    if payload.get("location"):
        comp.location = str(payload["location"])
    comp.clay_enriched_at = datetime.now(timezone.utc)

    db.add(
        IntegrationSyncLog(
            team_id=team_id,
            provider="clay",
            operation="webhook_inbound",
            status="success",
            records_processed=1,
            details={"domain": domain},
        )
    )
    await db.commit()
    return {"status": "accepted", "domain": domain}


@router.post("/webhooks/n8n/callback")
async def receive_n8n_callback(
    request: Request,
    x_ramain_webhook_secret: str = Header(default=""),
    db: AsyncSession = Depends(get_db),
):
    """Authenticated inbound callback endpoint for n8n scheduled workflows."""
    settings = get_settings()
    if settings.n8n_webhook_secret and settings.n8n_webhook_secret != "change-me-n8n-shared-secret":
        if x_ramain_webhook_secret != settings.n8n_webhook_secret:
            raise HTTPException(status_code=401, detail="Invalid n8n webhook secret")

    body = await request.json()
    action = body.get("action")
    if action == "check_follow_ups_due":
        now = datetime.now(timezone.utc)
        due_leads = (
            await db.execute(
                select(Lead, Company)
                .join(Company, Company.id == Lead.company_id)
                .where(Lead.next_follow_up_at.is_not(None), Lead.next_follow_up_at <= now, Lead.is_deleted.is_(False))
            )
        ).all()
        for lead, comp in due_leads:
            db.add(
                Notification(
                    team_id=lead.team_id,
                    title="Follow-up Due",
                    message=f"Follow-up scheduled for {comp.name} ({comp.domain}).",
                    category="follow_up_due",
                )
            )
        await db.commit()
        return {"status": "ok", "follow_ups_flagged": len(due_leads)}

    return {"status": "ok", "received_action": action}
