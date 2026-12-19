"""Company CRUD, Discovery Search, URL Batch Import, and CSV Upload routes."""

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_context, require_roles
from app.db.session import get_db
from app.integrations.apollo.adapter import ApolloAdapter
from app.integrations.sec_edgar.adapter import SecEdgarAdapter
from app.integrations.texas_tdi.adapter import TexasTdiAdapter
from app.integrations.wikidata.adapter import WikidataAdapter
from app.models.company import Company, CompanySource, Evidence, OperationalSignal, ResearchJob
from app.models.crm import Lead
from app.models.system import Integration, IntegrationSyncLog
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.company import (
    BulkCompanyImportRequest,
    CompanyCreate,
    CompanyDetailResponse,
    CompanyResponse,
    CompanyUpdate,
    DiscoverySearchRequest,
    ImportSummaryResponse,
    UrlBatchImportRequest,
)
from datetime import datetime, timezone
from app.services.discovery import (
    classify_insurance_discovery,
    compute_company_completeness,
    import_companies_from_csv,
    normalize_company_name_key,
    normalize_website_and_domain,
    upsert_company,
)
from app.services.events import emit_lifecycle_event
from app.services.job_worker import enqueue_research_job

router = APIRouter(tags=["Companies & Discovery"])


def _to_company_response(company: Company, lead: Optional[Lead] = None) -> CompanyResponse:
    is_incomplete, missing_fields = compute_company_completeness(company)
    return CompanyResponse(
        id=company.id,
        name=company.name,
        website=company.website,
        domain=company.domain,
        industry=company.industry,
        sub_industry=company.sub_industry,
        insurance_category=company.insurance_category,
        business_type=company.business_type,
        us_presence=company.us_presence,
        relevance_classification=company.relevance_classification,
        relevance_reason=company.relevance_reason,
        discovery_source_url=company.discovery_source_url,
        discovery_evidence=company.discovery_evidence,
        scale_indicator=company.scale_indicator,
        external_id=company.external_id,
        is_incomplete=is_incomplete,
        missing_fields=missing_fields,
        country=company.country,
        location=company.location,
        description=company.description,
        employee_count=company.employee_count,
        size_band=company.size_band,
        discovery_source=company.discovery_source,
        research_status=company.research_status,
        research_score=company.research_score,
        research_fit_tier=company.research_fit_tier,
        research_confidence=company.research_confidence,
        research_score_breakdown=company.research_score_breakdown or {},
        research_conclusion=company.research_conclusion,
        research_profile_json=company.research_profile_json or {},
        research_score_override=bool(company.research_score_override),
        research_score_override_reason=company.research_score_override_reason,
        qualification_status=company.qualification_status,
        apollo_org_id=company.apollo_org_id,
        hubspot_company_id=company.hubspot_company_id,
        clay_enriched_at=company.clay_enriched_at,
        last_researched_at=company.last_researched_at,
        discovered_at=company.discovered_at,
        lead_id=lead.id if lead else None,
        lead_score=lead.current_score if lead else None,
        priority=lead.priority if lead else None,
        pipeline_stage=lead.pipeline_stage if lead else None,
    )


@router.get("/companies", response_model=PaginatedResponse[CompanyResponse])
async def list_companies(
    search: Optional[str] = None,
    industry: Optional[str] = None,
    insurance_category: Optional[str] = None,
    relevance_classification: Optional[str] = None,
    us_presence: Optional[str] = None,
    incomplete_only: bool = False,
    country: Optional[str] = None,
    research_status: Optional[str] = None,
    discovery_source: Optional[str] = None,
    sort_by: str = Query(default="discovered_at", pattern="^(discovered_at|name|industry|insurance_category|relevance_classification)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Company, Lead)
        .outerjoin(Lead, (Lead.company_id == Company.id) & (Lead.team_id == Company.team_id))
        .where(Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
    )
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Company.name.ilike(like),
                Company.domain.ilike(like),
                Company.description.ilike(like),
            )
        )
    if industry:
        stmt = stmt.where(Company.industry == industry)
    if insurance_category:
        stmt = stmt.where(Company.insurance_category == insurance_category)
    if relevance_classification:
        stmt = stmt.where(Company.relevance_classification == relevance_classification)
    if us_presence:
        stmt = stmt.where(Company.us_presence == us_presence)
    if incomplete_only:
        stmt = stmt.where(
            or_(
                Company.website == "",
                Company.domain.like("unverified:%"),
                Company.insurance_category.is_(None),
                Company.insurance_category == "other",
                Company.location.is_(None),
                Company.discovery_source_url.is_(None),
            )
        )
    if country:
        stmt = stmt.where(Company.country == country)
    if research_status:
        stmt = stmt.where(Company.research_status == research_status)
    if discovery_source:
        stmt = stmt.where(Company.discovery_source == discovery_source)

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int((await db.execute(count_stmt)).scalar() or 0)

    order_col = getattr(Company, sort_by)
    stmt = stmt.order_by(order_col.asc() if sort_dir == "asc" else order_col.desc())
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)

    rows = (await db.execute(stmt)).all()
    return PaginatedResponse(
        items=[_to_company_response(c, l) for c, l in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/companies", response_model=CompanyResponse, status_code=201)
async def create_company(
    payload: CompanyCreate,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    try:
        company, created = await upsert_company(
            db=db,
            team_id=ctx.team.id,
            name=payload.name,
            website=payload.website,
            industry=payload.industry,
            sub_industry=payload.sub_industry,
            insurance_category=payload.insurance_category,
            business_type=payload.business_type,
            us_presence=payload.us_presence,
            relevance_classification=payload.relevance_classification,
            relevance_reason=payload.relevance_reason,
            discovery_evidence=payload.discovery_evidence,
            scale_indicator=payload.scale_indicator,
            external_id=payload.external_id,
            country=payload.country,
            location=payload.location,
            description=payload.description,
            employee_count=payload.employee_count,
            size_band=payload.size_band,
            discovery_source=payload.discovery_source,
            source_url=payload.source_url,
            apollo_org_id=payload.apollo_org_id,
            allow_missing_website=bool(payload.external_id and payload.source_url),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not created:
        raise HTTPException(status_code=409, detail=f"Company with domain '{company.domain}' already exists")

    await emit_lifecycle_event(
        db=db,
        team_id=ctx.team.id,
        event_name="company_imported",
        entity_type="company",
        entity_id=str(company.id),
        payload={"company_id": str(company.id), "domain": company.domain, "industry": company.industry},
        actor_user_id=ctx.user.id,
    )
    await db.commit()

    lead_res = await db.execute(select(Lead).where(Lead.company_id == company.id))
    return _to_company_response(company, lead_res.scalar_one_or_none())


@router.get("/companies/{company_id}", response_model=CompanyDetailResponse)
async def get_company_detail(
    company_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Company).where(
            Company.id == company_id,
            Company.team_id == ctx.team.id,
            Company.is_deleted.is_(False),
        )
    )
    company = res.scalar_one_or_none()
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    lead = (await db.execute(select(Lead).where(Lead.company_id == company.id))).scalar_one_or_none()
    sources = (
        await db.execute(select(CompanySource).where(CompanySource.company_id == company.id))
    ).scalars().all()
    evidence = (
        await db.execute(
            select(Evidence).where(Evidence.company_id == company.id).order_by(Evidence.observed_at.desc())
        )
    ).scalars().all()
    signals = (
        await db.execute(
            select(OperationalSignal)
            .where(OperationalSignal.company_id == company.id)
            .order_by(OperationalSignal.confidence_score.desc())
        )
    ).scalars().all()
    jobs = (
        await db.execute(
            select(ResearchJob).where(ResearchJob.company_id == company.id).order_by(ResearchJob.created_at.desc())
        )
    ).scalars().all()

    base = _to_company_response(company, lead)
    return CompanyDetailResponse(
        **base.model_dump(),
        sources=list(sources),
        evidence=list(evidence),
        signals=list(signals),
        research_jobs=list(jobs),
    )


@router.patch("/companies/{company_id}", response_model=CompanyResponse)
async def update_company(
    company_id: uuid.UUID,
    payload: CompanyUpdate,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Company).where(Company.id == company_id, Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
    )
    company = res.scalar_one_or_none()
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    updates = payload.model_dump(exclude_unset=True)
    if "website" in updates and updates["website"] is not None:
        try:
            canonical_url, domain = normalize_website_and_domain(updates["website"])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if domain != company.domain:
            dup = (
                await db.execute(
                    select(Company.id).where(
                        Company.team_id == ctx.team.id,
                        Company.domain == domain,
                        Company.id != company.id,
                    )
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise HTTPException(status_code=409, detail=f"Domain '{domain}' is already used by another company")
            company.domain = domain
        updates["website"] = canonical_url

    for field_name, val in updates.items():
        setattr(company, field_name, val)

    await db.commit()
    await db.refresh(company)
    lead = (await db.execute(select(Lead).where(Lead.company_id == company.id))).scalar_one_or_none()
    return _to_company_response(company, lead)


@router.delete("/companies/{company_id}", response_model=MessageResponse)
async def delete_company(
    company_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead"])),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Company).where(Company.id == company_id, Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
    )
    company = res.scalar_one_or_none()
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    company.is_deleted = True
    lead = (await db.execute(select(Lead).where(Lead.company_id == company.id))).scalar_one_or_none()
    if lead:
        lead.is_deleted = True
    await db.commit()
    return MessageResponse(message=f"Deleted company '{company.name}'")


@router.post("/companies/bulk-import", response_model=ImportSummaryResponse)
async def bulk_import_companies(
    payload: BulkCompanyImportRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    imported_ids: List[uuid.UUID] = []
    duplicates: List[str] = []
    errors: List[str] = []

    for item in payload.items:
        try:
            company, created = await upsert_company(
                db=db,
                team_id=ctx.team.id,
                name=item.name,
                website=item.website,
                industry=item.industry or "Insurance",
                sub_industry=item.sub_industry,
                insurance_category=item.insurance_category,
                business_type=item.business_type,
                us_presence=item.us_presence,
                relevance_classification=item.relevance_classification,
                relevance_reason=item.relevance_reason,
                discovery_evidence=item.discovery_evidence,
                scale_indicator=item.scale_indicator,
                external_id=item.external_id,
                country=item.country or "United States",
                location=item.location,
                description=item.description,
                employee_count=item.employee_count,
                size_band=item.size_band,
                discovery_source=item.discovery_source,
                source_url=item.source_url,
                apollo_org_id=item.apollo_org_id,
                allow_missing_website=bool(item.external_id and item.source_url),
            )
            if created:
                imported_ids.append(company.id)
                await emit_lifecycle_event(
                    db=db,
                    team_id=ctx.team.id,
                    event_name="company_imported",
                    entity_type="company",
                    entity_id=str(company.id),
                    payload={"company_id": str(company.id), "domain": company.domain, "source": item.discovery_source},
                    actor_user_id=ctx.user.id,
                )
                if payload.trigger_research:
                    await enqueue_research_job(db=db, team_id=ctx.team.id, company=company, actor_user_id=ctx.user.id)
            else:
                duplicates.append(company.domain)
        except ValueError as exc:
            errors.append(f"{item.name} ({item.website}): {exc}")

    await db.commit()
    return ImportSummaryResponse(
        imported_count=len(imported_ids),
        duplicate_count=len(duplicates),
        error_count=len(errors),
        imported_company_ids=imported_ids,
        duplicates=duplicates,
        errors=errors,
    )


@router.post("/discovery/import-urls", response_model=ImportSummaryResponse)
async def import_company_urls(
    payload: UrlBatchImportRequest,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    imported_ids: List[uuid.UUID] = []
    duplicates: List[str] = []
    errors: List[str] = []

    for item in payload.items:
        try:
            company, created = await upsert_company(
                db=db,
                team_id=ctx.team.id,
                name=item.name or "",
                website=item.url,
                industry=item.industry or "Insurance",
                country=item.country or "United States",
                discovery_source="url_import",
            )
            if created:
                imported_ids.append(company.id)
                await emit_lifecycle_event(
                    db=db,
                    team_id=ctx.team.id,
                    event_name="company_imported",
                    entity_type="company",
                    entity_id=str(company.id),
                    payload={"company_id": str(company.id), "domain": company.domain},
                    actor_user_id=ctx.user.id,
                )
                if payload.trigger_research:
                    await enqueue_research_job(db=db, team_id=ctx.team.id, company=company, actor_user_id=ctx.user.id)
            else:
                duplicates.append(company.domain)
        except ValueError as exc:
            errors.append(f"{item.url}: {exc}")

    await db.commit()

    return ImportSummaryResponse(
        imported_count=len(imported_ids),
        duplicate_count=len(duplicates),
        error_count=len(errors),
        imported_company_ids=imported_ids,
        duplicates=duplicates,
        errors=errors,
    )


@router.post("/discovery/import-csv", response_model=ImportSummaryResponse)
async def import_csv(
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a valid .csv file")

    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="CSV file exceeds 5 MB limit")

    try:
        summary = await import_companies_from_csv(db=db, team_id=ctx.team.id, file_bytes=content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if summary["imported_count"] > 0:
        await emit_lifecycle_event(
            db=db,
            team_id=ctx.team.id,
            event_name="company_imported",
            entity_type="batch",
            entity_id="csv_import",
            payload={"imported_count": summary["imported_count"], "source": "csv_import"},
            actor_user_id=ctx.user.id,
        )
    await db.commit()
    return ImportSummaryResponse(**summary)


@router.post("/discovery/search")
async def discovery_search(
    payload: DiscoverySearchRequest,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    """Search internal database, Texas TDI Open Data, Wikidata CC0, SEC EDGAR, or Apollo API."""
    if payload.source in {"texas_tdi", "wikidata"}:
        adapter = TexasTdiAdapter() if payload.source == "texas_tdi" else WikidataAdapter()
        res = await adapter.search_companies(payload.model_dump())
        db.add(
            IntegrationSyncLog(
                team_id=ctx.team.id,
                provider=payload.source,
                operation="search_companies",
                status="success" if res.ok else "error",
                records_processed=len(res.data or []) if isinstance(res.data, list) else 0,
                credits_consumed=0,
                error_message=None if res.ok else res.message,
            )
        )
        await db.commit()
        if not res.ok:
            raise HTTPException(status_code=502, detail=res.message)

        items = list(res.data or [])
        if payload.source == "texas_tdi" and payload.resolve_websites:
            wd = WikidataAdapter()
            for item in items[:15]:
                if not item.get("website"):
                    resolved = await wd.resolve_official_website(str(item.get("name") or ""))
                    if resolved:
                        item["website"] = resolved["website"]
                        item["domain"] = resolved["domain"]
                        item["needs_website"] = False
                        if resolved.get("employee_count") and not item.get("employee_count"):
                            item["employee_count"] = resolved["employee_count"]
                        if resolved.get("description") and not item.get("description"):
                            item["description"] = resolved["description"]

        existing_rows = (
            await db.execute(
                select(Company.domain, Company.external_id, Company.name).where(
                    Company.team_id == ctx.team.id, Company.is_deleted.is_(False)
                )
            )
        ).all()
        existing_domains = {r[0] for r in existing_rows}
        existing_ext_ids = {r[1] for r in existing_rows if r[1]}
        existing_name_keys = {normalize_company_name_key(r[2]) for r in existing_rows if r[2]}

        annotated = []
        for item in items:
            cat, us_p, rel, rel_reason = classify_insurance_discovery(
                name=str(item.get("name") or ""),
                insurance_category=item.get("insurance_category"),
                sub_industry=item.get("sub_industry"),
                business_type=item.get("business_type"),
                description=item.get("description"),
                country=str(item.get("country") or "United States"),
                us_presence=item.get("us_presence"),
                scale_indicator=item.get("scale_indicator"),
                discovery_evidence=item.get("discovery_evidence"),
                discovery_source=payload.source,
            )
            nk = normalize_company_name_key(str(item.get("name") or ""))
            dup = bool(
                (item.get("domain") and item.get("domain") in existing_domains)
                or (item.get("external_id") and item.get("external_id") in existing_ext_ids)
                or (nk and nk in existing_name_keys)
            )
            annotated.append(
                {
                    **item,
                    "insurance_category": cat,
                    "us_presence": us_p,
                    "relevance_classification": rel,
                    "relevance_reason": rel_reason,
                    "already_imported": dup,
                }
            )
        return {"source": payload.source, "results": annotated, "pagination": res.details, "message": res.message}

    if payload.source == "sec_edgar":
        sec = SecEdgarAdapter()
        res = await sec.search_companies(payload.model_dump())
        db.add(
            IntegrationSyncLog(
                team_id=ctx.team.id,
                provider="sec_edgar",
                operation="search_companies",
                status="success" if res.ok else "error",
                records_processed=len(res.data or []) if isinstance(res.data, list) else 0,
                credits_consumed=0,
                error_message=None if res.ok else res.message,
            )
        )
        await db.commit()
        if not res.ok:
            raise HTTPException(status_code=502, detail=res.message)

        existing_domains = set(
            (
                await db.execute(
                    select(Company.domain).where(Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
                )
            ).scalars().all()
        )
        existing_names = {
            n.lower()
            for n in (
                await db.execute(
                    select(Company.name).where(Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
                )
            ).scalars().all()
        }
        annotated = [
            {
                **item,
                "already_imported": bool(
                    (item.get("domain") and item.get("domain") in existing_domains)
                    or str(item.get("name") or "").lower() in existing_names
                ),
            }
            for item in (res.data or [])
        ]
        return {"source": "sec_edgar", "results": annotated, "pagination": res.details, "message": res.message}

    if payload.source == "apollo":
        int_res = await db.execute(
            select(Integration).where(Integration.team_id == ctx.team.id, Integration.provider == "apollo")
        )
        apollo_cfg = int_res.scalar_one_or_none()
        apollo = ApolloAdapter()
        if not apollo.api_key:
            raise HTTPException(
                status_code=400,
                detail="Apollo API key is not configured. Add APOLLO_API_KEY or use URL/CSV discovery.",
            )
        if apollo_cfg:
            today = datetime.now(timezone.utc).date()
            last_day = (apollo_cfg.last_sync_at.date() if apollo_cfg.last_sync_at else None)
            if last_day is not None and last_day < today:
                apollo_cfg.credits_used_today = 0
            if apollo_cfg.daily_credit_limit is not None and apollo_cfg.credits_used_today >= apollo_cfg.daily_credit_limit:
                # Company discovery search is 0 credits, still inform user if credit limit hit for enrichment
                pass

        res = await apollo.search_companies(payload.model_dump())
        if apollo_cfg:
            apollo_cfg.credits_used_today += res.credits_consumed
            if res.ok:
                apollo_cfg.status = "verified"
                apollo_cfg.last_sync_at = datetime.now(timezone.utc)
                apollo_cfg.last_error = None
            else:
                apollo_cfg.status = "blocked" if res.details.get("blocked") else "error"
                apollo_cfg.last_error = res.message
            db.add(
                IntegrationSyncLog(
                    team_id=ctx.team.id,
                    provider="apollo",
                    operation="search_companies",
                    status="success" if res.ok else "error",
                    records_processed=len(res.data or []) if isinstance(res.data, list) else 0,
                    credits_consumed=res.credits_consumed,
                    error_message=None if res.ok else res.message,
                )
            )
            await db.commit()

        if not res.ok:
            raise HTTPException(status_code=400, detail=res.message)

        existing_domains = set(
            (
                await db.execute(
                    select(Company.domain).where(Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
                )
            ).scalars().all()
        )
        annotated = [
            {**item, "already_imported": item.get("domain") in existing_domains}
            for item in (res.data or [])
        ]
        return {"source": "apollo", "results": annotated, "pagination": res.details, "message": res.message}

    # Internal database search
    stmt = select(Company).where(Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
    if payload.industry:
        stmt = stmt.where(Company.industry == payload.industry)
    if payload.country:
        stmt = stmt.where(Company.country == payload.country)
    if payload.size_band:
        stmt = stmt.where(Company.size_band == payload.size_band)
    if payload.keywords:
        kw_clauses = [
            or_(Company.name.ilike(f"%{kw}%"), Company.description.ilike(f"%{kw}%"))
            for kw in payload.keywords
            if kw.strip()
        ]
        if kw_clauses:
            stmt = stmt.where(or_(*kw_clauses))

    stmt = stmt.order_by(Company.discovered_at.desc()).offset((payload.page - 1) * payload.per_page).limit(payload.per_page)
    items = (await db.execute(stmt)).scalars().all()
    return {
        "source": "internal",
        "results": [_to_company_response(c).model_dump() for c in items],
        "message": f"Found {len(items)} matching companies in internal database.",
    }


@router.get("/discovery/history")
async def discovery_history(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Company.discovery_source, func.count(Company.id), func.max(Company.discovered_at))
        .where(Company.team_id == ctx.team.id, Company.is_deleted.is_(False))
        .group_by(Company.discovery_source)
    )
    return [
        {"source": src, "count": int(cnt), "last_discovered_at": last_dt.isoformat() if last_dt else None}
        for src, cnt, last_dt in res.all()
    ]
