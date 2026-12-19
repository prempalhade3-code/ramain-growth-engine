"""Company discovery, URL/domain normalization, category/relevance classification, deduplication & CSV import."""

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

VALID_INSURANCE_CATEGORIES = {
    "pc_carrier",
    "mga",
    "tpa",
    "insurance_brokerage",
    "claims_management",
    "other",
}

INSURANCE_CATEGORY_LABELS: Dict[str, str] = {
    "pc_carrier": "P&C Insurance Carrier",
    "mga": "Managing General Agent (MGA)",
    "tpa": "Third-Party Administrator (TPA)",
    "insurance_brokerage": "Insurance Brokerage",
    "claims_management": "Claims Management",
    "other": "Other / Non-Target",
}

LEGAL_SUFFIX_TOKENS = {
    "inc", "incorporated", "llc", "llp", "lp", "ltd", "limited", "plc",
    "corp", "corporation", "co", "company", "the", "holdings", "holding", "group",
}

NON_TARGET_VENDOR_TERMS = (
    "software", "saas", "insurtech vendor", "core system", "duck creek",
    "guidewire", "applied systems", "vertafore", "life insurance only",
    "life & annuity", "annuities", "dental insurance", "vision insurance",
    "title agency", "title direct", "pre-need", "life settlement",
    "funeral", "pet insurance", "ehealth", "comparison site", "lead generation",
)

TARGET_CATEGORY_TERMS = {
    "pc_carrier": ("property and casualty", "property & casualty", "p&c", "casualty", "homeowners", "automobile", "workers' compensation", "auto insurance", "indemnity", "mutual insurance", "fire insurance", "specialty insurance"),
    "mga": ("managing general", "mga", "program administrator", "underwriting manager", "specialty risk"),
    "tpa": ("third-party administrator", "third party administrator", "tpa", "claims administrator", "benefits administration", "management services"),
    "insurance_brokerage": ("brokerage", "insurance broker", "risk management services", "insurance agency", "insurance services", "intermediaries"),
    "claims_management": ("claims management", "claims services", "adjuster", "public adjuster", "loss adjusting", "subrogation", "claims handling"),
}


def normalize_website_and_domain(raw_url: str) -> Tuple[str, str]:
    """Normalize a raw website URL or domain into (canonical_url, clean_domain)."""
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("Website URL cannot be empty")
    if cleaned.lower().count("http://") + cleaned.lower().count("https://") > 1:
        raise ValueError(f"Malformed website URL: '{raw_url}'")
    if not cleaned.startswith(("http://", "https://")):
        cleaned = f"https://{cleaned}"
    parsed = urlparse(cleaned)
    host = (parsed.netloc or parsed.path).lower().strip()
    host = host.split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if not host or not DOMAIN_REGEX.match(host):
        raise ValueError(f"Invalid website domain: '{raw_url}'")
    if "linkedin.com" in host:
        raise ValueError("LinkedIn URLs are not permitted as company websites")
    canonical_url = f"https://{host}"
    validate_public_http_url(canonical_url, allow_localhost=False)
    return canonical_url, host


def normalize_company_name_key(name: str) -> str:
    """Normalize legal entity names conservatively for cross-source deduplication."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (name or "").lower())
    tokens = [tok for tok in cleaned.split() if tok not in LEGAL_SUFFIX_TOKENS]
    return " ".join(tokens).strip()


def infer_name_from_domain(domain: str) -> str:
    """Derive a clean placeholder company name from a domain when none is provided."""
    base = domain.split(".")[0]
    return base.replace("-", " ").replace("_", " ").title()


def classify_insurance_discovery(
    *,
    name: str,
    insurance_category: Optional[str] = None,
    sub_industry: Optional[str] = None,
    business_type: Optional[str] = None,
    description: Optional[str] = None,
    country: str = "United States",
    us_presence: Optional[str] = None,
    scale_indicator: Optional[str] = None,
    discovery_evidence: Optional[str] = None,
    discovery_source: str = "manual",
) -> Tuple[str, str, str, str]:
    """Deterministic Stage-1 discovery qualification (NEVER marks high buying intent).

    Returns: (insurance_category, us_presence, relevance_classification, relevance_reason)
    """
    combined = " ".join(
        str(x or "") for x in (name, sub_industry, business_type, description, discovery_evidence)
    ).lower()

    # Determine US presence honestly
    c_low = (country or "").strip().lower()
    if us_presence in {"verified_us", "non_us", "unknown"}:
        resolved_us = us_presence
    elif c_low in {"united states", "us", "usa"}:
        resolved_us = "verified_us"
    elif c_low:
        resolved_us = "non_us"
    else:
        resolved_us = "unknown"

    # Determine category
    cat = (insurance_category or "").strip().lower()
    if cat not in VALID_INSURANCE_CATEGORIES:
        cat = ""
    if not cat:
        for cand_cat, terms in TARGET_CATEGORY_TERMS.items():
            if any(t in combined for t in terms):
                cat = cand_cat
                break
    if not cat:
        cat = "other"

    if resolved_us == "non_us":
        return (
            cat,
            resolved_us,
            "not_relevant",
            f"Company country ('{country}') is outside the US target market.",
        )

    if any(bad in combined for bad in NON_TARGET_VENDOR_TERMS):
        return (
            "other" if cat == "other" else cat,
            resolved_us,
            "not_relevant",
            "Public metadata indicates a software/insurtech vendor, life/dental/title-only line, or non-target business.",
        )

    if cat == "other":
        return (
            "other",
            resolved_us,
            "needs_review",
            "Insufficient category evidence to confirm fit within the 5 target US insurance categories.",
        )

    label = INSURANCE_CATEGORY_LABELS.get(cat, cat)
    has_regulatory_or_scale = bool(scale_indicator) or discovery_source in {"texas_tdi", "sec_edgar"}
    if cat == "tpa" and discovery_source == "texas_tdi" and "adjuster" in combined and not any(
        k in combined for k in ("third-party", "third party", "tpa", "administrat", "ccmsi", "cannon cochran", "sedgwick", "gallagher bassett", "broadspire", "corvel")
    ):
        return (
            cat,
            resolved_us,
            "needs_review",
            f"Matched TX TDI Adjuster registry under {label}; confirm TPA operations before outreach.",
        )
    if cat == "insurance_brokerage" and not has_regulatory_or_scale and not description:
        return (
            cat,
            resolved_us,
            "needs_review",
            "Listed as brokerage/agency without operational scale evidence yet (rule out small local agencies).",
        )
    if resolved_us == "verified_us":
        extra = f" Scale evidence: {scale_indicator}." if scale_indicator else ""
        return (
            cat,
            resolved_us,
            "relevant",
            f"Matches US target category '{label}' based on discovery source evidence.{extra} (Industry fit only — not buying intent.)",
        )
    return (
        cat,
        resolved_us,
        "needs_review",
        f"Category appears to be '{label}', but US headquarters/operations need verification.",
    )


def compute_company_completeness(company: Company) -> Tuple[bool, List[str]]:
    """Identify incomplete discovery records honestly."""
    missing: List[str] = []
    if not company.website or not company.website.startswith(("http://", "https://")) or company.domain.startswith("unverified:"):
        missing.append("official_website")
    if not company.insurance_category or company.insurance_category == "other":
        missing.append("insurance_category")
    if not company.location or company.us_presence != "verified_us":
        missing.append("us_location")
    if not company.discovery_source_url:
        missing.append("discovery_source_url")
    return (len(missing) > 0, missing)


async def _find_existing_duplicate(
    db: AsyncSession,
    team_id: uuid.UUID,
    domain: str,
    name: str,
    external_id: Optional[str],
) -> Optional[Tuple[Company, str]]:
    """Check domain, external regulatory ID, and conservative normalized legal name."""
    # 1. Exact normalized domain match
    if domain and not domain.startswith("unverified:"):
        res = await db.execute(select(Company).where(Company.team_id == team_id, Company.domain == domain))
        row = res.scalar_one_or_none()
        if row is not None:
            return row, "domain"

    # 2. Exact external regulatory ID match (NAIC/NPN/CIK/WD)
    if external_id:
        res = await db.execute(select(Company).where(Company.team_id == team_id, Company.external_id == external_id))
        row = res.scalar_one_or_none()
        if row is not None:
            return row, "external_id"

    # 3. Conservative legal name match (prevents cross-source duplicates between TDI, SEC, Wikidata)
    target_key = normalize_company_name_key(name)
    if target_key and len(target_key) >= 4:
        all_rows = (
            await db.execute(select(Company).where(Company.team_id == team_id, Company.is_deleted.is_(False)))
        ).scalars().all()
        for cand in all_rows:
            if normalize_company_name_key(cand.name) == target_key:
                return cand, "normalized_name"
    return None


def _merge_company_fields(
    existing: Company,
    *,
    canonical_url: Optional[str],
    domain: Optional[str],
    insurance_category: str,
    business_type: Optional[str],
    us_presence: str,
    relevance_classification: str,
    relevance_reason: str,
    discovery_source_url: Optional[str],
    discovery_evidence: Optional[str],
    scale_indicator: Optional[str],
    external_id: Optional[str],
    location: Optional[str],
    description: Optional[str],
    employee_count: Optional[int],
    size_band: Optional[str],
    sub_industry: Optional[str],
    apollo_org_id: Optional[str],
) -> None:
    """Enrich an existing record with missing factual fields from a second verified source."""
    if canonical_url and domain and (not existing.website or existing.domain.startswith("unverified:")):
        existing.website = canonical_url
        existing.domain = domain
    if not existing.insurance_category or existing.insurance_category == "other":
        existing.insurance_category = insurance_category
    if business_type and not existing.business_type:
        existing.business_type = business_type
    if sub_industry and not existing.sub_industry:
        existing.sub_industry = sub_industry
    if us_presence == "verified_us" and existing.us_presence != "verified_us":
        existing.us_presence = "verified_us"
    if existing.relevance_classification == "needs_review" and relevance_classification in {"relevant", "not_relevant"}:
        existing.relevance_classification = relevance_classification
        existing.relevance_reason = relevance_reason
    if discovery_source_url and not existing.discovery_source_url:
        existing.discovery_source_url = discovery_source_url
    if discovery_evidence and (not existing.discovery_evidence or len(discovery_evidence) > len(existing.discovery_evidence)):
        existing.discovery_evidence = discovery_evidence
    if scale_indicator and not existing.scale_indicator:
        existing.scale_indicator = scale_indicator
    if external_id and not existing.external_id:
        existing.external_id = external_id
    if location and (not existing.location or existing.location == "United States" or existing.location == "Licensed in Texas, US"):
        existing.location = location
    if description and not existing.description:
        existing.description = description
    if employee_count and not existing.employee_count:
        existing.employee_count = employee_count
    if size_band and not existing.size_band:
        existing.size_band = size_band
    if apollo_org_id and not existing.apollo_org_id:
        existing.apollo_org_id = apollo_org_id


async def upsert_company(
    db: AsyncSession,
    team_id: uuid.UUID,
    name: str,
    website: Optional[str] = None,
    industry: str = "Insurance",
    sub_industry: Optional[str] = None,
    insurance_category: Optional[str] = None,
    business_type: Optional[str] = None,
    us_presence: Optional[str] = None,
    relevance_classification: Optional[str] = None,
    relevance_reason: Optional[str] = None,
    discovery_evidence: Optional[str] = None,
    scale_indicator: Optional[str] = None,
    external_id: Optional[str] = None,
    country: str = "United States",
    location: Optional[str] = None,
    description: Optional[str] = None,
    employee_count: Optional[int] = None,
    size_band: Optional[str] = None,
    discovery_source: str = "manual",
    source_url: Optional[str] = None,
    apollo_org_id: Optional[str] = None,
    allow_missing_website: bool = False,
) -> Tuple[Company, bool]:
    """Insert a verified company or merge into an existing duplicate (domain, external_id, or name).

    Never creates companies with insufficient identity information.
    Returns (company, created_boolean).
    """
    clean_name = (name or "").strip()
    canonical_url: Optional[str] = None
    domain: str = ""

    if website and str(website).strip():
        canonical_url, domain = normalize_website_and_domain(str(website))
    elif allow_missing_website and external_id and source_url and clean_name:
        canonical_url = ""
        safe_ext = re.sub(r"[^a-z0-9:_-]", "", external_id.lower())
        domain = f"unverified:{safe_ext}"
    else:
        raise ValueError("Company requires a verified website URL or an external regulatory ID + source URL")

    if not clean_name:
        if domain.startswith("unverified:"):
            raise ValueError("Company name is required when website is missing")
        clean_name = infer_name_from_domain(domain)

    # Classify industry relevance (kept strictly separate from buying intent)
    auto_cat, auto_us, auto_rel, auto_reason = classify_insurance_discovery(
        name=clean_name,
        insurance_category=insurance_category,
        sub_industry=sub_industry,
        business_type=business_type,
        description=description,
        country=country,
        us_presence=us_presence,
        scale_indicator=scale_indicator,
        discovery_evidence=discovery_evidence,
        discovery_source=discovery_source,
    )
    resolved_cat = auto_cat
    resolved_us = auto_us
    resolved_rel = relevance_classification if relevance_classification in {"relevant", "needs_review", "not_relevant"} else auto_rel
    resolved_reason = relevance_reason or auto_reason
    resolved_source_url = source_url or (canonical_url or None)

    dup = await _find_existing_duplicate(db, team_id, domain, clean_name, external_id)
    if dup is not None:
        existing, _reason = dup
        if not existing.is_deleted:
            # Merge missing factual fields from second source & record provenance source link
            old_domain = existing.domain
            _merge_company_fields(
                existing,
                canonical_url=canonical_url or None,
                domain=(domain if not domain.startswith("unverified:") else None),
                insurance_category=resolved_cat,
                business_type=business_type,
                us_presence=resolved_us,
                relevance_classification=resolved_rel,
                relevance_reason=resolved_reason,
                discovery_source_url=resolved_source_url,
                discovery_evidence=discovery_evidence,
                scale_indicator=scale_indicator,
                external_id=external_id,
                location=location,
                description=description,
                employee_count=employee_count,
                size_band=size_band,
                sub_industry=sub_industry,
                apollo_org_id=apollo_org_id,
            )
            if existing.domain != old_domain:
                await db.flush()
            if resolved_source_url:
                existing_src = (
                    await db.execute(
                        select(CompanySource.id).where(
                            CompanySource.company_id == existing.id,
                            CompanySource.url == resolved_source_url,
                        )
                    )
                ).scalar_one_or_none()
                if existing_src is None:
                    db.add(
                        CompanySource(
                            team_id=team_id,
                            company_id=existing.id,
                            source_type=discovery_source,
                            url=resolved_source_url,
                            title=f"Merged duplicate from {discovery_source}",
                        )
                    )
            await db.flush()
            return existing, False

        # Restore soft-deleted record cleanly
        existing.is_deleted = False
        existing.name = clean_name or existing.name
        existing.website = canonical_url or existing.website
        existing.domain = domain if not domain.startswith("unverified:") else existing.domain
        existing.industry = industry.strip() or existing.industry
        existing.insurance_category = resolved_cat
        existing.business_type = business_type or existing.business_type
        existing.country = country.strip() or existing.country
        existing.location = location or existing.location
        existing.us_presence = resolved_us
        existing.relevance_classification = resolved_rel
        existing.relevance_reason = resolved_reason
        existing.discovery_source = discovery_source
        existing.discovery_source_url = resolved_source_url or existing.discovery_source_url
        existing.discovery_evidence = discovery_evidence or existing.discovery_evidence
        existing.scale_indicator = scale_indicator or existing.scale_indicator
        existing.external_id = external_id or existing.external_id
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
        name=clean_name,
        website=canonical_url or "",
        domain=domain,
        industry=industry.strip() or "Other",
        sub_industry=sub_industry,
        insurance_category=resolved_cat,
        business_type=business_type,
        us_presence=resolved_us,
        relevance_classification=resolved_rel,
        relevance_reason=resolved_reason,
        discovery_source_url=resolved_source_url,
        discovery_evidence=discovery_evidence,
        scale_indicator=scale_indicator,
        external_id=external_id,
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

    if resolved_source_url:
        db.add(
            CompanySource(
                team_id=team_id,
                company_id=company.id,
                source_type=discovery_source,
                url=resolved_source_url,
                title=f"Discovered via {discovery_source}",
            )
        )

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
        ins_cat = pick_col(row, ["insurance_category", "category", "segment"])
        biz_type = pick_col(row, ["business_type", "type"])
        country = pick_col(row, ["country", "geography", "region"]) or "United States"
        location = pick_col(row, ["location", "city", "headquarters", "state"])
        description = pick_col(row, ["description", "summary", "about"])
        size_band = pick_col(row, ["size_band", "company_size", "size", "employees_range"])
        source_url = pick_col(row, ["source_url", "discovery_source_url"])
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
                insurance_category=ins_cat,
                business_type=biz_type,
                country=country,
                location=location,
                description=description,
                employee_count=employee_count,
                size_band=size_band,
                source_url=source_url,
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
