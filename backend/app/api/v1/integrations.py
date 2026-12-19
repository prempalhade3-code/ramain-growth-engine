"""Third-party integrations management, credit-guarded Apollo/Clay/HubSpot ops, and hardened webhooks."""

import csv
import hmac
import io
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import AuthContext, get_current_context, require_roles
from app.core.url_safety import sanitize_csv_cell, validate_public_http_url
from app.db.session import get_db
from app.integrations.apollo.adapter import ApolloAdapter
from app.integrations.clay.adapter import ClayAdapter
from app.integrations.hubspot.adapter import HubSpotAdapter
from app.integrations.n8n.adapter import N8NAdapter
from app.integrations.posthog.adapter import PostHogAdapter
from app.models.company import Company
from app.models.crm import Contact, Deal, Lead
from app.models.system import Integration, IntegrationSyncLog, Notification
from app.schemas.integrations import (
    ApolloPeopleRevealRequest,
    ApolloPeopleSearchRequest,
    ClayWebhookTriggerRequest,
    HubSpotSyncRequest,
    IntegrationResponse,
    IntegrationSyncLogResponse,
    IntegrationTestResponse,
    IntegrationUpdateRequest,
)
from app.services.contacts import create_contact_for_company
from app.services.scoring import recalculate_lead_score

router = APIRouter(tags=["Integrations & Webhooks"])

ALLOWED_CONFIG_KEYS: Dict[str, set[str]] = {
    "apollo": {"configured_via_env"},
    "clay": {"configured_via_env", "webhook_url"},
    "hubspot": {"configured_via_env", "auto_sync"},
    "n8n": {"configured_via_env", "webhook_base_url"},
    "posthog": {"configured_via_env"},
}


def _reset_daily_credits_if_needed(row: Integration) -> None:
    today = datetime.now(timezone.utc).date()
    if row.last_sync_at is not None and row.last_sync_at.date() < today:
        row.credits_used_today = 0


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
    rows = list(res.scalars().all())
    for r in rows:
        if r.provider == "apollo":
            _reset_daily_credits_if_needed(r)
    return rows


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
        allowed_keys = ALLOWED_CONFIG_KEYS.get(provider, set())
        merged = dict(row.config or {})
        for k, v in payload.config.items():
            if k not in allowed_keys:
                raise HTTPException(status_code=400, detail=f"Unsupported config key '{k}' for {provider}")
            if k == "webhook_url" and v:
                try:
                    validate_public_http_url(str(v), allow_localhost=False)
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            if k == "webhook_base_url" and v:
                try:
                    # Allow localhost only for local self-hosted n8n Community Edition
                    validate_public_http_url(str(v), allow_localhost=True)
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            merged[k] = v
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
    if result.ok:
        row.status = "connected"
        row.last_error = None
        row.last_sync_at = now
    elif result.details.get("blocked"):
        row.status = "blocked"
        row.last_error = result.message
    elif provider == "clay" and result.details.get("webhook_configured"):
        row.status = "configured"
        row.last_error = result.message
    elif provider == "apollo" and not get_settings().apollo_api_key:
        row.status = "not_configured"
        row.last_error = result.message
    elif provider == "hubspot" and not get_settings().hubspot_access_token:
        row.status = "not_configured"
        row.last_error = result.message
    elif provider == "n8n" and not ((row.config or {}).get("webhook_base_url") or get_settings().n8n_webhook_base_url):
        row.status = "not_configured"
        row.last_error = result.message
    elif provider == "posthog" and not get_settings().posthog_api_key:
        row.status = "not_configured"
        row.last_error = result.message
    elif provider == "clay" and not ((row.config or {}).get("webhook_url") or get_settings().clay_webhook_url):
        row.status = "not_configured"
        row.last_error = result.message
    else:
        row.status = "error"
        row.last_error = result.message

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
            select(Company).where(Company.id == payload.company_id, Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if comp is None:
        raise HTTPException(status_code=404, detail="Company not found")

    apollo_row = (
        await db.execute(
            select(Integration).where(Integration.team_id == ctx.team.id, Integration.provider == "apollo")
        )
    ).scalar_one()
    _reset_daily_credits_if_needed(apollo_row)

    adapter = ApolloAdapter()
    result = await adapter.search_contacts(
        {"domain": comp.domain, "titles": payload.titles, "per_page": payload.per_page}
    )

    apollo_row.credits_used_today += result.credits_consumed
    db.add(
        IntegrationSyncLog(
            team_id=ctx.team.id,
            provider="apollo",
            operation="search_contacts_api_search",
            status="success" if result.ok else "error",
            records_processed=len(result.data or []) if isinstance(result.data, list) else 0,
            credits_consumed=result.credits_consumed,
            error_message=None if result.ok else result.message,
        )
    )

    if not result.ok:
        apollo_row.status = "blocked" if result.details.get("blocked") else "error"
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

    apollo_row.status = "verified"
    apollo_row.last_sync_at = datetime.now(timezone.utc)
    apollo_row.last_error = None
    await db.commit()
    return {"message": result.message, "contacts_saved": saved_count, "rate_limits": result.details.get("rate_limits", {})}


@router.post("/integrations/apollo/reveal-contacts")
async def apollo_reveal_contacts(
    payload: ApolloPeopleRevealRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    """Selectively reveal Apollo contact names & business emails via /people/bulk_match (credit-guarded)."""
    if not payload.confirm_credit_spend:
        raise HTTPException(
            status_code=400,
            detail="Explicit confirmation required (confirm_credit_spend=true) before consuming Apollo reveal credits.",
        )

    apollo_row = (
        await db.execute(
            select(Integration).where(Integration.team_id == ctx.team.id, Integration.provider == "apollo")
        )
    ).scalar_one()
    _reset_daily_credits_if_needed(apollo_row)
    if (
        apollo_row.daily_credit_limit is not None
        and apollo_row.credits_used_today + len(payload.contact_ids) > apollo_row.daily_credit_limit
    ):
        raise HTTPException(status_code=429, detail="Revealing these contacts would exceed the daily Apollo credit limit.")

    contacts = (
        await db.execute(
            select(Contact).where(
                Contact.team_id == ctx.team.id,
                Contact.id.in_(payload.contact_ids),
                Contact.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    if not contacts:
        raise HTTPException(status_code=404, detail="No matching contacts found")

    person_ids = [c.apollo_person_id for c in contacts if c.apollo_person_id]
    if not person_ids:
        raise HTTPException(status_code=400, detail="Selected contacts do not have Apollo person IDs to reveal.")

    adapter = ApolloAdapter()
    result = await adapter.enrich_people_bulk(person_ids)
    apollo_row.credits_used_today += result.credits_consumed
    db.add(
        IntegrationSyncLog(
            team_id=ctx.team.id,
            provider="apollo",
            operation="reveal_contacts_bulk_match",
            status="success" if result.ok else "error",
            records_processed=len(result.data or []) if isinstance(result.data, list) else 0,
            credits_consumed=result.credits_consumed,
            error_message=None if result.ok else result.message,
        )
    )
    if not result.ok:
        apollo_row.status = "blocked" if result.details.get("blocked") else "error"
        apollo_row.last_error = result.message
        await db.commit()
        raise HTTPException(status_code=400, detail=result.message)

    by_apollo_id = {c.apollo_person_id: c for c in contacts if c.apollo_person_id}
    revealed = 0
    for match in result.data or []:
        if not isinstance(match, dict):
            continue
        pid = match.get("id")
        contact = by_apollo_id.get(pid)
        if contact is None:
            continue
        if match.get("name"):
            contact.full_name = str(match["name"]).strip()
        if match.get("title"):
            contact.job_title = str(match["title"]).strip()
        email = match.get("email")
        if email and "email_not_unlocked" not in str(email):
            contact.email = str(email).strip().lower()
            contact.verification_status = "source_verified"
        if match.get("linkedin_url"):
            contact.public_profile_url = str(match["linkedin_url"])
        revealed += 1

    apollo_row.status = "verified"
    apollo_row.last_sync_at = datetime.now(timezone.utc)
    apollo_row.last_error = None
    await db.commit()
    return {"message": result.message, "revealed_count": revealed, "credits_consumed": result.credits_consumed}


@router.post("/integrations/apollo/enrich/{company_id}")
async def apollo_enrich_company(
    company_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    comp = (
        await db.execute(
            select(Company).where(Company.id == company_id, Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if comp is None:
        raise HTTPException(status_code=404, detail="Company not found")

    apollo_row = (
        await db.execute(
            select(Integration).where(Integration.team_id == ctx.team.id, Integration.provider == "apollo")
        )
    ).scalar_one()
    _reset_daily_credits_if_needed(apollo_row)
    if apollo_row.daily_credit_limit is not None and apollo_row.credits_used_today >= apollo_row.daily_credit_limit:
        raise HTTPException(status_code=429, detail="Daily Apollo credit limit reached")

    adapter = ApolloAdapter()
    result = await adapter.enrich_company(comp.domain)
    apollo_row.credits_used_today += result.credits_consumed
    db.add(
        IntegrationSyncLog(
            team_id=ctx.team.id,
            provider="apollo",
            operation="enrich_company",
            status="success" if result.ok else "error",
            records_processed=1 if result.ok else 0,
            credits_consumed=result.credits_consumed,
            error_message=None if result.ok else result.message,
        )
    )
    if not result.ok:
        apollo_row.status = "blocked" if result.details.get("blocked") else "error"
        apollo_row.last_error = result.message
        await db.commit()
        raise HTTPException(status_code=400, detail=result.message)

    org = result.data or {}
    if isinstance(org, dict):
        if org.get("id"):
            comp.apollo_org_id = str(org["id"])
        if org.get("short_description") and not comp.description:
            comp.description = str(org["short_description"])
        if org.get("estimated_num_employees"):
            comp.employee_count = int(org["estimated_num_employees"])
        if org.get("city") or org.get("state"):
            comp.location = ", ".join(filter(None, [org.get("city"), org.get("state")]))

    apollo_row.status = "verified"
    apollo_row.last_sync_at = datetime.now(timezone.utc)
    apollo_row.last_error = None
    await recalculate_lead_score(db=db, team_id=ctx.team.id, company_id=comp.id, actor_user_id=ctx.user.id)
    await db.commit()
    return {"message": result.message, "company_id": str(comp.id), "employee_count": comp.employee_count}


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
            select(Company).where(
                Company.team_id == ctx.team.id,
                Company.id.in_(payload.company_ids),
                Company.is_deleted.is_(False),
            )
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
            },
            idempotency_key=f"ramain-{comp.id}",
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
                Lead.is_deleted.is_(False),
                Lead.current_score >= min_score,
            )
            .order_by(Lead.current_score.desc())
        )
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["company_id", "name", "domain", "website", "industry", "country", "score", "priority"])
    for comp, lead in rows:
        writer.writerow(
            [
                sanitize_csv_cell(v)
                for v in [
                    str(comp.id),
                    comp.name,
                    comp.domain,
                    comp.website,
                    comp.industry,
                    comp.country,
                    lead.current_score,
                    lead.priority,
                ]
            ]
        )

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
            select(Company).where(Company.id == payload.company_id, Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if comp is None:
        raise HTTPException(status_code=404, detail="Company not found")

    lead = (
        await db.execute(select(Lead).where(Lead.company_id == comp.id, Lead.team_id == ctx.team.id))
    ).scalar_one_or_none()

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
                    "pipeline_stage": lead.pipeline_stage if lead else None,
                },
                external_company_id=hs_company_id,
            )
            if c_res.ok and isinstance(c_res.data, dict):
                c.hubspot_contact_id = c_res.data.get("hubspot_contact_id")
                contacts_synced += 1

    deals_synced = 0
    if payload.sync_deal:
        deals = (
            await db.execute(
                select(Deal).where(Deal.company_id == comp.id, Deal.team_id == ctx.team.id)
            )
        ).scalars().all()
        for d in deals:
            d_res = await adapter.sync_deal(
                {
                    "title": d.title,
                    "value_usd": d.value_usd,
                    "hubspot_deal_id": d.hubspot_deal_id,
                },
                external_company_id=hs_company_id,
            )
            if d_res.ok and isinstance(d_res.data, dict):
                d.hubspot_deal_id = d_res.data.get("hubspot_deal_id")
                deals_synced += 1

    hs_row.status = "verified"
    hs_row.last_sync_at = datetime.now(timezone.utc)
    hs_row.last_error = None
    db.add(
        IntegrationSyncLog(
            team_id=ctx.team.id,
            provider="hubspot",
            operation="sync_company_contacts_deals",
            status="success",
            records_processed=1 + contacts_synced + deals_synced,
        )
    )
    await db.commit()
    return {
        "message": "Synced with HubSpot CRM",
        "hubspot_company_id": comp.hubspot_company_id,
        "contacts_synced": contacts_synced,
        "deals_synced": deals_synced,
    }


@router.post("/webhooks/clay/{team_id}")
async def receive_clay_webhook(
    team_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Receive enrichment payloads from Clay tables (fail-closed auth via secret/HMAC)."""
    settings = get_settings()
    if not settings.clay_webhook_secret:
        raise HTTPException(
            status_code=503,
            detail="Clay inbound webhook is disabled until CLAY_WEBHOOK_SECRET is configured.",
        )

    raw = await request.body()
    adapter = ClayAdapter()
    if not adapter.verify_inbound_request(raw, dict(request.headers)):
        raise HTTPException(status_code=401, detail="Invalid Clay webhook signature or auth header")

    payload: Dict[str, Any] = await request.json()
    domain = str(payload.get("domain") or payload.get("company_domain") or "").strip().lower().removeprefix("www.")
    if not domain:
        raise HTTPException(status_code=400, detail="Payload missing domain")

    comp = (
        await db.execute(
            select(Company).where(Company.team_id == team_id, Company.domain == domain, Company.is_deleted.is_(False))
        )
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

    clay_row_in = (
        await db.execute(select(Integration).where(Integration.team_id == team_id, Integration.provider == "clay"))
    ).scalar_one_or_none()
    if clay_row_in is not None:
        clay_row_in.status = "verified"
        clay_row_in.last_sync_at = datetime.now(timezone.utc)
        clay_row_in.last_error = None
    await recalculate_lead_score(db=db, team_id=team_id, company_id=comp.id)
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
    """Authenticated inbound callback endpoint for n8n scheduled workflows (fail-closed)."""
    settings = get_settings()
    if not settings.n8n_webhook_secret or settings.n8n_webhook_secret == "change-me-n8n-shared-secret":
        raise HTTPException(
            status_code=503,
            detail="n8n callback endpoint disabled until a strong N8N_WEBHOOK_SECRET is configured.",
        )
    if not x_ramain_webhook_secret or not hmac.compare_digest(x_ramain_webhook_secret, settings.n8n_webhook_secret):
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
