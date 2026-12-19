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
    ApolloCompanySearchRequest,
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
from app.services.qualification import evaluate_company_qualification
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

    log_status = "success" if result.ok else ("configured" if row.status == "configured" else "error")
    db.add(
        IntegrationSyncLog(
            team_id=ctx.team.id,
            provider=provider,
            operation="test_connection",
            status=log_status,
            error_message=None if (result.ok or row.status == "configured") else result.message,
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


@router.post("/integrations/apollo/company-search")
async def apollo_company_search(
    payload: ApolloCompanySearchRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    """Search companies via Apollo (0-credit mixed_companies/search) and optionally import deduplicated records."""
    apollo_row = (
        await db.execute(
            select(Integration).where(Integration.team_id == ctx.team.id, Integration.provider == "apollo")
        )
    ).scalar_one()
    _reset_daily_credits_if_needed(apollo_row)

    adapter = ApolloAdapter()
    result = await adapter.search_companies(payload.model_dump())

    apollo_row.credits_used_today += result.credits_consumed
    db.add(
        IntegrationSyncLog(
            team_id=ctx.team.id,
            provider="apollo",
            operation="search_companies",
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

    rows = result.data if isinstance(result.data, list) else []
    created_count = 0
    skipped_duplicates = 0
    failed_count = 0

    if payload.import_results:
        for item in rows:
            domain = str(item.get("domain") or "").strip().lower()
            if not domain:
                failed_count += 1
                continue
            existing = (
                await db.execute(
                    select(Company).where(
                        Company.team_id == ctx.team.id,
                        Company.domain == domain,
                        Company.is_deleted.is_(False),
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                skipped_duplicates += 1
                if item.get("apollo_org_id") and not existing.apollo_org_id:
                    existing.apollo_org_id = str(item["apollo_org_id"])
                continue
            db.add(
                Company(
                    team_id=ctx.team.id,
                    name=item.get("name") or domain,
                    website=item.get("website") or f"https://{domain}",
                    domain=domain,
                    industry=item.get("industry") or "Insurance",
                    country=item.get("country") or "United States",
                    location=item.get("location"),
                    employee_count=item.get("employee_count"),
                    description=item.get("description"),
                    discovery_source="apollo",
                    apollo_org_id=item.get("apollo_org_id"),
                    domain_verification_status="probable",
                    domain_source="apollo",
                    discovered_at=datetime.now(timezone.utc),
                )
            )
            created_count += 1

    apollo_row.status = "verified"
    apollo_row.last_sync_at = datetime.now(timezone.utc)
    apollo_row.last_error = None
    await db.commit()
    return {
        "message": result.message,
        "discovered_count": len(rows),
        "created_count": created_count,
        "skipped_duplicates": skipped_duplicates,
        "failed_count": failed_count,
        "companies": rows,
        "pagination": {
            "page": result.details.get("page", payload.page),
            "per_page": result.details.get("per_page", payload.per_page),
            "total_entries": result.details.get("total_entries", len(rows)),
            "total_pages": result.details.get("total_pages", 1),
        },
        "rate_limits": result.details.get("rate_limits", {}),
    }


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
        {
            "domain": comp.domain,
            "organization_name": comp.name,
            "titles": payload.titles,
            "seniorities": payload.seniorities,
            "department": payload.department,
            "location": payload.location,
            "page": payload.page,
            "per_page": payload.per_page,
        }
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

    existing_keys = {
        (c.full_name.strip().lower(), c.job_title.strip().lower())
        for c in (
            await db.execute(
                select(Contact).where(
                    Contact.team_id == ctx.team.id,
                    Contact.company_id == comp.id,
                    Contact.is_deleted.is_(False),
                )
            )
        ).scalars().all()
    }
    discovered_count = len(result.data or [])
    created_count = 0
    skipped_duplicates = 0
    failed_count = 0
    for person in result.data or []:
        try:
            key = (str(person["full_name"]).strip().lower(), str(person["job_title"]).strip().lower())
            if key in existing_keys:
                skipped_duplicates += 1
                continue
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
                # Apollo return alone is never independent email verification
                verification_status="unverified",
                actor_user_id=ctx.user.id,
            )
            existing_keys.add(key)
            created_count += 1
        except Exception:
            failed_count += 1

    await evaluate_company_qualification(db=db, team_id=ctx.team.id, company_id=comp.id)
    apollo_row.status = "verified"
    apollo_row.last_sync_at = datetime.now(timezone.utc)
    apollo_row.last_error = None
    await db.commit()
    return {
        "message": result.message,
        "discovered_count": discovered_count,
        "contacts_saved": created_count,
        "created_count": created_count,
        "skipped_duplicates": skipped_duplicates,
        "failed_count": failed_count,
        "rate_limits": result.details.get("rate_limits", {}),
    }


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
            # Preserve existing manual verification; never claim Apollo alone = verified
            if contact.verification_status not in {"user_verified"}:
                contact.verification_status = "unverified"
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
        if org.get("estimated_num_employees") and not comp.employee_count:
            comp.employee_count = int(org["estimated_num_employees"])
        if (org.get("city") or org.get("state")) and not comp.location:
            comp.location = ", ".join(filter(None, [org.get("city"), org.get("state")]))

    apollo_row.status = "verified"
    apollo_row.last_sync_at = datetime.now(timezone.utc)
    apollo_row.last_error = None
    await recalculate_lead_score(db=db, team_id=ctx.team.id, company_id=comp.id, actor_user_id=ctx.user.id)
    await evaluate_company_qualification(db=db, team_id=ctx.team.id, company_id=comp.id)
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
                "insurance_category": comp.insurance_category,
                "location": comp.location,
                "employee_count": comp.employee_count,
                "research_score": comp.research_score,
                "account_fit_score": comp.account_fit_score,
                "priority_tier": comp.priority_tier,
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
    min_score: int = 0,
    qualified_only: bool = False,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    """Export company records (with research & qualification fields) for selective enrichment in Clay."""
    from sqlalchemy import or_

    stmt = (
        select(Company, Lead)
        .outerjoin(
            Lead,
            (Lead.company_id == Company.id) & (Lead.team_id == ctx.team.id) & (Lead.is_deleted.is_(False)),
        )
        .where(Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
    )
    if qualified_only:
        stmt = stmt.where(
            or_(
                Company.qualification_status == "qualified",
                Company.priority_tier.in_(["tier_1", "tier_2"]),
                Lead.is_human_approved.is_(True),
                Lead.current_score >= max(min_score, 50),
            )
        )
    elif min_score > 0:
        stmt = stmt.where(
            or_(
                Lead.current_score >= min_score,
                Company.research_score >= min_score,
                Company.account_fit_score >= min_score,
            )
        )

    rows = (await db.execute(stmt.order_by(Company.name.asc()))).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "company_id",
            "name",
            "domain",
            "website",
            "industry",
            "insurance_category",
            "country",
            "location",
            "employee_count",
            "research_status",
            "research_score",
            "account_fit_score",
            "qualification_status",
            "priority_tier",
            "lead_score",
            "priority",
            "pipeline_stage",
            "workflows",
        ]
    )
    for comp, lead in rows:
        profile = comp.research_profile_json if isinstance(comp.research_profile_json, dict) else {}
        sec_b = profile.get("B_operational_overview") if isinstance(profile.get("B_operational_overview"), dict) else {}
        wfs = sec_b.get("publicly_established_workflows") or []
        wf_text = "; ".join(str(w) for w in wfs) if isinstance(wfs, list) else ""
        writer.writerow(
            [
                sanitize_csv_cell(v)
                for v in [
                    str(comp.id),
                    comp.name,
                    comp.domain,
                    comp.website or "",
                    comp.industry,
                    comp.insurance_category or "",
                    comp.country,
                    comp.location or "",
                    comp.employee_count if comp.employee_count is not None else "",
                    comp.research_status or "",
                    comp.research_score if comp.research_score is not None else "",
                    comp.account_fit_score if comp.account_fit_score is not None else "",
                    comp.qualification_status or "",
                    comp.priority_tier or "",
                    lead.current_score if lead is not None else 0,
                    lead.priority if lead is not None else "unqualified",
                    lead.pipeline_stage if lead is not None else "discovered",
                    wf_text,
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

    # Only fill missing fields or avoid overwriting existing verified information with blanks
    if payload.get("description") and not comp.description:
        comp.description = str(payload["description"])
    if payload.get("employee_count") and not comp.employee_count:
        try:
            comp.employee_count = int(payload["employee_count"])
        except (TypeError, ValueError):
            pass
    if payload.get("location") and not comp.location:
        comp.location = str(payload["location"])
    if payload.get("parent_company") and not comp.parent_company:
        comp.parent_company = str(payload["parent_company"])
    if payload.get("sub_industry") and not comp.sub_industry:
        comp.sub_industry = str(payload["sub_industry"])
    comp.clay_enriched_at = datetime.now(timezone.utc)

    # Support optional enriched contact records from Clay webhook callbacks
    contacts_payload: List[Dict[str, Any]] = []
    if isinstance(payload.get("contacts"), list):
        contacts_payload = [c for c in payload["contacts"] if isinstance(c, dict)]
    elif isinstance(payload.get("contact"), dict):
        contacts_payload = [payload["contact"]]

    contacts_added = 0
    for c_item in contacts_payload:
        c_name = str(c_item.get("full_name") or c_item.get("name") or "").strip()
        c_title = str(c_item.get("job_title") or c_item.get("title") or "").strip()
        if not c_name or not c_title:
            continue
        c_email = str(c_item.get("email") or "").strip().lower() or None
        await create_contact_for_company(
            db=db,
            team_id=team_id,
            company_id=comp.id,
            full_name=c_name,
            job_title=c_title,
            email=c_email,
            public_profile_url=c_item.get("public_profile_url") or c_item.get("linkedin_url"),
            data_source="clay",
            verification_status="unverified",
        )
        contacts_added += 1

    clay_row_in = (
        await db.execute(select(Integration).where(Integration.team_id == team_id, Integration.provider == "clay"))
    ).scalar_one_or_none()
    if clay_row_in is not None:
        clay_row_in.status = "verified"
        clay_row_in.last_sync_at = datetime.now(timezone.utc)
        clay_row_in.last_error = None
    await recalculate_lead_score(db=db, team_id=team_id, company_id=comp.id)
    await evaluate_company_qualification(db=db, team_id=team_id, company_id=comp.id)
    db.add(
        IntegrationSyncLog(
            team_id=team_id,
            provider="clay",
            operation="webhook_inbound",
            status="success",
            records_processed=1 + contacts_added,
            details={"domain": domain, "contacts_added": contacts_added},
        )
    )
    await db.commit()
    return {"status": "accepted", "domain": domain, "contacts_added": contacts_added}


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
