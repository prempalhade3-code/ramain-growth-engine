"""Decision-maker Contacts CRUD, CSV import, and workflow-based title recommendations."""

import io
import uuid
from typing import List, Optional

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_context, require_roles
from app.db.session import get_db
from app.models.company import Company, OperationalSignal
from app.models.crm import Contact
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.crm import ContactCreate, ContactResponse, ContactUpdate
from app.services.contacts import create_contact_for_company, recommend_target_titles
from app.services.events import emit_lifecycle_event

router = APIRouter(prefix="/contacts", tags=["Contacts & Decision-Makers"])


@router.get("", response_model=PaginatedResponse[ContactResponse])
async def list_contacts(
    search: Optional[str] = None,
    company_id: Optional[uuid.UUID] = None,
    verification_status: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Contact, Company.name)
        .join(Company, Company.id == Contact.company_id)
        .where(
            Contact.team_id == ctx.team.id,
            Contact.is_deleted.is_(False),
            Company.is_deleted.is_(False),
        )
    )
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Contact.full_name.ilike(like),
                Contact.job_title.ilike(like),
                Contact.email.ilike(like),
                Company.name.ilike(like),
            )
        )
    if company_id:
        stmt = stmt.where(Contact.company_id == company_id)
    if verification_status:
        stmt = stmt.where(Contact.verification_status == verification_status)

    total = int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0)
    stmt = stmt.order_by(Contact.collected_at.desc()).offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(stmt)).all()

    items = [
        ContactResponse(
            id=c.id,
            company_id=c.company_id,
            company_name=comp_name,
            full_name=c.full_name,
            job_title=c.job_title,
            public_profile_url=c.public_profile_url,
            email=c.email,
            data_source=c.data_source,
            verification_status=c.verification_status,
            collected_at=c.collected_at,
            relevance=c.relevance,
            relevance_rationale=c.relevance_rationale,
            associated_workflow=c.associated_workflow,
            apollo_person_id=c.apollo_person_id,
            hubspot_contact_id=c.hubspot_contact_id,
        )
        for c, comp_name in rows
    ]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=ContactResponse, status_code=201)
async def create_contact(
    payload: ContactCreate,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    comp_res = await db.execute(
        select(Company).where(
            Company.id == payload.company_id,
            Company.team_id == ctx.team.id,
            Company.is_deleted.is_(False),
        )
    )
    company = comp_res.scalar_one_or_none()
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    contact = await create_contact_for_company(
        db=db,
        team_id=ctx.team.id,
        company_id=company.id,
        full_name=payload.full_name,
        job_title=payload.job_title,
        public_profile_url=payload.public_profile_url,
        email=str(payload.email) if payload.email else None,
        data_source=payload.data_source,
        verification_status=payload.verification_status,
        relevance=payload.relevance,
        associated_workflow=payload.associated_workflow,
        actor_user_id=ctx.user.id,
    )

    await emit_lifecycle_event(
        db=db,
        team_id=ctx.team.id,
        event_name="decision_maker_identified",
        entity_type="contact",
        entity_id=str(contact.id),
        payload={"company_id": str(company.id), "title": contact.job_title},
        actor_user_id=ctx.user.id,
    )
    await db.commit()
    await db.refresh(contact)

    return ContactResponse(
        id=contact.id,
        company_id=contact.company_id,
        company_name=company.name,
        full_name=contact.full_name,
        job_title=contact.job_title,
        public_profile_url=contact.public_profile_url,
        email=contact.email,
        data_source=contact.data_source,
        verification_status=contact.verification_status,
        collected_at=contact.collected_at,
        relevance=contact.relevance,
        relevance_rationale=contact.relevance_rationale,
        associated_workflow=contact.associated_workflow,
        apollo_person_id=contact.apollo_person_id,
        hubspot_contact_id=contact.hubspot_contact_id,
    )


@router.patch("/{contact_id}", response_model=ContactResponse)
async def update_contact(
    contact_id: uuid.UUID,
    payload: ContactUpdate,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead", "sdr"])),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Contact, Company.name)
        .join(Company, Company.id == Contact.company_id)
        .where(Contact.id == contact_id, Contact.team_id == ctx.team.id, Contact.is_deleted.is_(False))
    )
    row = res.first()
    if row is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    contact, comp_name = row

    for field_name, val in payload.model_dump(exclude_unset=True).items():
        if field_name == "email" and val is not None:
            val = str(val).lower()
        setattr(contact, field_name, val)

    await db.commit()
    await db.refresh(contact)
    return ContactResponse(
        id=contact.id,
        company_id=contact.company_id,
        company_name=comp_name,
        full_name=contact.full_name,
        job_title=contact.job_title,
        public_profile_url=contact.public_profile_url,
        email=contact.email,
        data_source=contact.data_source,
        verification_status=contact.verification_status,
        collected_at=contact.collected_at,
        relevance=contact.relevance,
        relevance_rationale=contact.relevance_rationale,
        associated_workflow=contact.associated_workflow,
        apollo_person_id=contact.apollo_person_id,
        hubspot_contact_id=contact.hubspot_contact_id,
    )


@router.delete("/{contact_id}", response_model=MessageResponse)
async def delete_contact(
    contact_id: uuid.UUID,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead"])),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Contact).where(Contact.id == contact_id, Contact.team_id == ctx.team.id, Contact.is_deleted.is_(False))
    )
    contact = res.scalar_one_or_none()
    if contact is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    contact.is_deleted = True
    await db.commit()
    return MessageResponse(message=f"Deleted contact '{contact.full_name}'")


@router.get("/recommend-titles/{company_id}", response_model=List[str])
async def get_recommended_titles(
    company_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    comp = (
        await db.execute(select(Company).where(Company.id == company_id, Company.team_id == ctx.team.id))
    ).scalar_one_or_none()
    if comp is None:
        raise HTTPException(status_code=404, detail="Company not found")
    signals = list(
        (
            await db.execute(
                select(OperationalSignal).where(
                    OperationalSignal.company_id == company_id,
                    OperationalSignal.team_id == ctx.team.id,
                )
            )
        ).scalars().all()
    )
    return recommend_target_titles(comp.industry, signals)


@router.post("/import-csv")
async def import_contacts_csv(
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
        df = pd.read_csv(io.BytesIO(content))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid CSV: {exc}") from exc

    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    imported = 0
    errors: List[str] = []

    for idx, row in df.iterrows():
        domain = str(row.get("domain") or row.get("company_domain") or "").strip().lower().removeprefix("www.")
        full_name = str(row.get("full_name") or row.get("name") or "").strip()
        job_title = str(row.get("job_title") or row.get("title") or "").strip()
        if not domain or not full_name or not job_title or domain == "nan":
            errors.append(f"Row {int(idx) + 2}: domain, full_name, and job_title are required")
            continue

        comp = (
            await db.execute(
                select(Company).where(
                    Company.team_id == ctx.team.id,
                    Company.domain == domain,
                    Company.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if comp is None:
            errors.append(f"Row {int(idx) + 2}: company domain '{domain}' not found in workspace")
            continue

        email = str(row.get("email") or "").strip()
        if not email or email.lower() == "nan":
            email = None

        await create_contact_for_company(
            db=db,
            team_id=ctx.team.id,
            company_id=comp.id,
            full_name=full_name,
            job_title=job_title,
            email=email,
            public_profile_url=str(row.get("public_profile_url") or "") or None,
            data_source="csv_import",
            verification_status="unverified",
            associated_workflow=str(row.get("associated_workflow") or "") or None,
            actor_user_id=ctx.user.id,
        )
        imported += 1

    await db.commit()
    return {"imported_count": imported, "error_count": len(errors), "errors": errors}
