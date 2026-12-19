"""Company discovery, URL/domain normalization, duplicate detection, and CSV import."""

import io
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.url_safety import validate_public_http_url
from app.models.company import Company, CompanySource
from app.models.crm import Lead

DOMAIN_REGEX = re.compile(r"^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$")


def normalize_website_and_domain(raw_url: str) -> Tuple[str, str]:
    """Normalize a raw website URL or domain into (canonical_url, clean_domain)."""
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("Website URL cannot be empty")
    if not cleaned.startswith(("http://", "https://")):
        cleaned = f"https://{cleaned}"
    parsed = urlparse(cleaned)
    host = (parsed.netloc or parsed.path).lower().strip()
    host = host.split(":")[0]  # strip port if present
    if host.startswith("www."):
        host = host[4:]
    if not host or not DOMAIN_REGEX.match(host):
        raise ValueError(f"Invalid website domain: '{raw_url}'")
    if "linkedin.com" in host:
        raise ValueError("LinkedIn URLs are not permitted as company websites")
    canonical_url = f"https://{host}"
    validate_public_http_url(canonical_url, allow_localhost=False)
    return canonical_url, host


def infer_name_from_domain(domain: str) -> str:
    """Derive a clean placeholder company name from a domain when none is provided."""
    base = domain.split(".")[0]
    return base.replace("-", " ").replace("_", " ").title()


async def upsert_company(
    db: AsyncSession,
    team_id: uuid.UUID,
    name: str,
    website: str,
    industry: str = "Insurance",
    sub_industry: Optional[str] = None,
    country: str = "United States",
    location: Optional[str] = None,
    description: Optional[str] = None,
    employee_count: Optional[int] = None,
    size_band: Optional[str] = None,
    discovery_source: str = "manual",
    source_url: Optional[str] = None,
    apollo_org_id: Optional[str] = None,
) -> Tuple[Company, bool]:
    """Insert a company or return existing duplicate matched by normalized domain.

    Returns (company, created_boolean).
    """
    canonical_url, domain = normalize_website_and_domain(website)

    existing_res = await db.execute(
        select(Company).where(
            Company.team_id == team_id,
            Company.domain == domain,
        )
    )
    existing = existing_res.scalar_one_or_none()
    if existing is not None:
        if not existing.is_deleted:
            return existing, False
        # Restore soft-deleted company record instead of failing with UniqueConstraint IntegrityError
        existing.is_deleted = False
        existing.name = name.strip() or existing.name
        existing.website = canonical_url
        existing.industry = industry.strip() or existing.industry
        existing.country = country.strip() or existing.country
        existing.discovery_source = discovery_source
        existing.discovered_at = datetime.now(timezone.utc)
        if apollo_org_id:
            existing.apollo_org_id = apollo_org_id
        lead_res = await db.execute(select(Lead).where(Lead.team_id == team_id, Lead.company_id == existing.id))
        lead = lead_res.scalar_one_or_none()
        if lead is not None:
            lead.is_deleted = False
        else:
            db.add(Lead(team_id=team_id, company_id=existing.id, pipeline_stage="discovered", current_score=0, priority="low"))
        await db.flush()
        return existing, True

    now = datetime.now(timezone.utc)
    company = Company(
        team_id=team_id,
        name=name.strip() or infer_name_from_domain(domain),
        website=canonical_url,
        domain=domain,
        industry=industry.strip() or "Other",
        sub_industry=sub_industry,
        country=country.strip() or "United States",
        location=location,
        description=description,
        employee_count=employee_count,
        size_band=size_band,
        discovery_source=discovery_source,
        research_status="pending",
        qualification_status="unreviewed",
        apollo_org_id=apollo_org_id,
        discovered_at=now,
    )
    db.add(company)
    await db.flush()

    db.add(
        CompanySource(
            team_id=team_id,
            company_id=company.id,
            source_type=discovery_source,
            url=source_url or canonical_url,
            title=f"Discovered via {discovery_source}",
        )
    )

    # Every discovered company receives a tracked Lead record in stage 'discovered'
    db.add(
        Lead(
            team_id=team_id,
            company_id=company.id,
            pipeline_stage="discovered",
            current_score=0,
            priority="low",
        )
    )
    await db.flush()
    return company, True


async def import_companies_from_csv(
    db: AsyncSession,
    team_id: uuid.UUID,
    file_bytes: bytes,
) -> Dict[str, Any]:
    """Parse a CSV upload via pandas and import deduplicated companies."""
    try:
        df = pd.read_csv(io.BytesIO(file_bytes))
    except Exception as exc:
        raise ValueError(f"Unable to parse CSV file: {exc}") from exc

    if df.empty:
        raise ValueError("Uploaded CSV contains no rows")

    # Normalize column headers
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]

    def pick_col(row: pd.Series, candidates: List[str]) -> Optional[str]:
        for col in candidates:
            if col in row and pd.notna(row[col]):
                val = str(row[col]).strip()
                if val and val.lower() != "nan":
                    return val
        return None

    imported_ids: List[uuid.UUID] = []
    duplicates: List[str] = []
    errors: List[str] = []

    for idx, row in df.iterrows():
        row_num = int(idx) + 2
        website = pick_col(row, ["website", "url", "company_url", "domain", "web"])
        name = pick_col(row, ["name", "company", "company_name", "organization"])
        if not website:
            errors.append(f"Row {row_num}: missing website/domain column")
            continue
        industry = pick_col(row, ["industry", "sector", "vertical"]) or "Insurance"
        country = pick_col(row, ["country", "geography", "region"]) or "United States"
        location = pick_col(row, ["location", "city", "headquarters", "state"])
        description = pick_col(row, ["description", "summary", "about"])
        size_band = pick_col(row, ["size_band", "company_size", "size", "employees_range"])
        emp_raw = pick_col(row, ["employee_count", "employees", "headcount"])
        employee_count: Optional[int] = None
        if emp_raw:
            try:
                employee_count = int(float(emp_raw.replace(",", "")))
            except ValueError:
                employee_count = None

        try:
            company, created = await upsert_company(
                db=db,
                team_id=team_id,
                name=name or "",
                website=website,
                industry=industry,
                country=country,
                location=location,
                description=description,
                employee_count=employee_count,
                size_band=size_band,
                discovery_source="csv_import",
            )
            if created:
                imported_ids.append(company.id)
            else:
                duplicates.append(company.domain)
        except ValueError as exc:
            errors.append(f"Row {row_num}: {exc}")

    return {
        "imported_count": len(imported_ids),
        "duplicate_count": len(duplicates),
        "error_count": len(errors),
        "imported_company_ids": imported_ids,
        "duplicates": duplicates,
        "errors": errors,
    }
