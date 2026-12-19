"""Public job-posting discovery (Greenhouse/Lever/Ashby), manual ingestion, and operational duty extraction."""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from html import unescape
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.url_safety import validate_public_http_url


def is_safe_public_url(url: str) -> tuple[bool, str]:
    try:
        validate_public_http_url(url)
        return True, ""
    except ValueError as exc:
        return False, str(exc)
from app.models.company import Company, Evidence
from app.models.gtm import BuyingIntentSignal, JobPosting, JobResponsibility

logger = get_logger(__name__)

# Generic filler phrases that must NOT be treated as evidence of repetitive computer work
_GENERIC_EXCLUSIONS = (
    "fast-paced environment",
    "excellent communication skills",
    "team player",
    "self-starter",
    "detail oriented",
    "detail-oriented",
    "passion for",
    "strong work ethic",
    "ability to multitask",
    "equal opportunity employer",
    "competitive salary",
    "health insurance benefits",
)

# Concrete operational duty patterns mapped to insurance workflow categories
DUTY_PATTERNS: List[Tuple[str, str, re.Pattern[str], str]] = [
    (
        "FNOL & Claims Intake",
        "Intake & triage incoming claims",
        re.compile(r"\b(first notice of loss|fnol|claims? intake|set up new claims?|assign claims?|triage claims?)\b", re.I),
        "DIRECT",
    ),
    (
        "Claims Data Entry & Processing",
        "Enter or process claims records",
        re.compile(r"\b(enter(?:ing)? claims?|process(?:ing)? claims?|claims? data entry|key(?:ing)? claims?|update claims? (?:system|records?|files?))\b", re.I),
        "DIRECT",
    ),
    (
        "Claims Documentation & Loss Runs",
        "Review or prepare claims docs / loss runs",
        re.compile(r"\b(loss runs?|claims? documentation|gather(?:ing)? (?:claim )?documents?|medical records? review|police reports?|adjuster notes?)\b", re.I),
        "DIRECT",
    ),
    (
        "Policy Administration",
        "Administer policies, endorsements, renewals",
        re.compile(r"\b(policy administration|process(?:ing)? endorsements?|renewals? processing|bind(?:ing)? polic(?:y|ies)|issue policies|certificates? of insurance|coi)\b", re.I),
        "DIRECT",
    ),
    (
        "Underwriting Data Entry & Submissions",
        "Process underwriting submissions / quotes",
        re.compile(r"\b(submission(?:s)? (?:intake|processing|clearance|entry)|underwriting (?:support|data entry|assistant)|acord forms?|quote entry|rating engine)\b", re.I),
        "DIRECT",
    ),
    (
        "Document Collection & Verification",
        "Collect, verify, index, or audit documents",
        re.compile(r"\b(document (?:collection|verification|indexing|review|processing)|verify(?:ing)? documents?|follow up for missing documents?|pdf|scanning|indexing)\b", re.I),
        "DIRECT",
    ),
    (
        "Premium, Billing & Invoice Processing",
        "Process invoices, billing, or premiums",
        re.compile(r"\b(invoice(?:s)? processing|accounts? payable|billing reconciliation|premium accounting|cash application|process(?:ing)? payments?|direct bill)\b", re.I),
        "DIRECT",
    ),
    (
        "Finance Ops & Reconciliation",
        "Reconcile accounts, ledgers, or spreadsheets",
        re.compile(r"\b(reconcil(?:e|ing|iation)|ledger|month[- ]end close|excel spreadsheets?|pivot tables?|vlookup|audit(?:ing)? (?:records?|accounts?|bordereau))\b", re.I),
        "DIRECT",
    ),
    (
        "Broker & Carrier Portal Operations",
        "Navigate carrier/broker portals",
        re.compile(r"\b(carrier portals?|broker portals?|web portals?|agency management system|ams|online portals?|upload(?:ing)? to portals?)\b", re.I),
        "DIRECT",
    ),
    (
        "Multi-System Data Transfer",
        "Move or key data across multiple systems",
        re.compile(r"\b(multiple systems?|data transfer|copy(?:ing)? (?:and )?paste|re-?key(?:ing)?|dual entry|cross-?system|legacy systems?|manual(?:ly)? enter(?:ing)?|manual data entry)\b", re.I),
        "DIRECT",
    ),
    (
        "Claims Status & Follow-Up",
        "Track and send claims status updates",
        re.compile(r"\b(claims? status updates?|follow(?:ing)? up on claims?|status inquiries|diary management|pending claims?)\b", re.I),
        "INDIRECT",
    ),
    (
        "Repetitive Back-Office Administration",
        "Perform repetitive operational tasks",
        re.compile(r"\b(repetitive|high[- ]volume|back[- ]office|administrative tasks?|data entry|clerical|processing queue|work queue)\b", re.I),
        "INDIRECT",
    ),
]

# Literal software/platform names (only matched when explicitly written in the posting)
KNOWN_SYSTEMS = [
    "Guidewire", "ClaimCenter", "PolicyCenter", "BillingCenter", "Duck Creek",
    "Applied Epic", "Vertafore", "AMS360", "Sagitta", "Tam", "HawkSoft",
    "Salesforce", "ServiceNow", "Workday", "SAP", "Oracle", "NetSuite",
    "Excel", "Microsoft Excel", "SharePoint", "Outlook", "ImageRight",
    "OnBase", "DocuSign", "Ventiv", "Origami Risk", "Majesco", "Sapiens",
    "Insurity", "BriteCore", "Federato", "Socotra", "Snapsheet", "CCC ONE",
    "Mitchell", "Xactimate", "QuickBooks", "Coupa", "Concur", "Power BI",
]


def _content_hash(*parts: str) -> str:
    raw = "|".join((p or "").strip().lower() for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _strip_html(raw: str) -> str:
    if "<" in raw and ">" in raw:
        soup = BeautifulSoup(raw, "html.parser")
        return re.sub(r"\s+", " ", soup.get_text(separator=" ")).strip()
    return re.sub(r"\s+", " ", unescape(raw or "")).strip()


def _split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+|•|▪|\* ", text)
    return [re.sub(r"\s+", " ", p).strip() for p in parts if len(p.strip()) >= 20]


def _find_systems(text: str) -> List[str]:
    found: List[str] = []
    for sys_name in KNOWN_SYSTEMS:
        if re.search(rf"\b{re.escape(sys_name)}\b", text, re.I):
            found.append(sys_name)
    return found


def extract_responsibilities_from_text(raw_description: str) -> List[Dict[str, Any]]:
    """Extract concrete, quoted operational duties from a job description."""
    clean_text = _strip_html(raw_description)
    if not clean_text:
        return []

    sentences = _split_sentences(clean_text)
    findings: List[Dict[str, Any]] = []
    seen_passages: set[str] = set()

    for sent in sentences:
        sent_low = sent.lower()
        # Skip generic filler sentences if they contain no concrete workflow verbs
        is_generic_only = any(g in sent_low for g in _GENERIC_EXCLUSIONS)

        for category, action, pattern, ev_level in DUTY_PATTERNS:
            if not pattern.search(sent):
                continue
            if is_generic_only and ev_level == "INDIRECT":
                continue

            snippet = sent[:480]
            dedup_key = f"{category}|{snippet.lower()[:120]}"
            if dedup_key in seen_passages:
                continue
            seen_passages.add(dedup_key)

            systems = _find_systems(snippet)
            confidence = "high" if (ev_level == "DIRECT" and systems) else ("medium" if ev_level == "DIRECT" else "low")
            sys_note = f" Explicitly mentions: {', '.join(systems)}." if systems else ""
            findings.append(
                {
                    "quoted_passage": snippet,
                    "workflow_category": category,
                    "action_performed": action,
                    "system_mentioned": ", ".join(systems) if systems else None,
                    "evidence_level": ev_level,
                    "confidence_level": confidence,
                    "relevance_explanation": (
                        f"Job description specifies '{action.lower()}' within {category}.{sys_note}"
                    ),
                }
            )
            break  # One primary category per sentence to avoid flooding duplicates

    return findings[:25]


def detect_hiring_intent_signal(title: str, description: str, findings: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Identify whether a job posting represents a legitimate operational buying-intent signal."""
    title_low = (title or "").lower()
    direct_count = sum(1 for f in findings if f["evidence_level"] == "DIRECT")
    if direct_count == 0:
        return None

    signal_type = None
    strength = "weak"
    if any(k in title_low for k in ("automation", "digital transformation", "process improvement", "rpa", "intelligent automation")):
        signal_type = "hiring_automation_transformation"
        strength = "strong"
    elif any(k in title_low for k in ("claims operations", "claims specialist", "claims processor", "claims adjuster", "fnol", "loss run")):
        signal_type = "hiring_claims_ops"
        strength = "strong" if direct_count >= 2 else "medium"
    elif any(k in title_low for k in ("underwriting assistant", "underwriting operations", "submission", "policy admin")):
        signal_type = "hiring_underwriting_ops"
        strength = "strong" if direct_count >= 2 else "medium"
    elif any(k in title_low for k in ("accounts payable", "billing", "reconciliation", "finance operations")):
        signal_type = "hiring_finance_ops"
        strength = "medium"
    elif direct_count >= 2:
        signal_type = "hiring_repetitive_ops"
        strength = "medium"

    if not signal_type:
        return None

    return {
        "signal_type": signal_type,
        "strength": strength,
        "confidence_level": "high" if strength == "strong" else "medium",
        "supporting_excerpt": findings[0]["quoted_passage"][:400],
        "notes": f"Derived from job posting '{title}' with {direct_count} direct operational duty excerpt(s).",
    }


async def ingest_job_posting(
    db: AsyncSession,
    team_id: uuid.UUID,
    company_id: uuid.UUID,
    title: str,
    raw_description: str,
    posting_url: Optional[str] = None,
    department: Optional[str] = None,
    location: Optional[str] = None,
    ats_provider: str = "manual",
    external_job_id: Optional[str] = None,
    published_at: Optional[str] = None,
) -> Tuple[JobPosting, List[JobResponsibility], bool]:
    """Persist a job posting (deduplicated), extract operational responsibilities, and link Evidence rows.

    Returns (job_posting, created_responsibilities, is_new).
    """
    now = datetime.now(timezone.utc)
    clean_desc = _strip_html(raw_description)
    c_hash = _content_hash(title, external_job_id or "", posting_url or "", clean_desc[:800])

    existing = (
        await db.execute(
            select(JobPosting).where(
                JobPosting.team_id == team_id,
                JobPosting.company_id == company_id,
                JobPosting.content_hash == c_hash,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.last_checked_at = now
        existing.is_active = True
        existing_resps = list(
            (
                await db.execute(
                    select(JobResponsibility).where(JobResponsibility.job_posting_id == existing.id)
                )
            ).scalars().all()
        )
        return existing, existing_resps, False

    posting = JobPosting(
        team_id=team_id,
        company_id=company_id,
        title=title.strip()[:300],
        department=department.strip()[:150] if department else None,
        location=location.strip()[:200] if location else None,
        posting_url=posting_url.strip()[:1000] if posting_url else None,
        ats_provider=ats_provider,
        external_job_id=external_job_id,
        published_at=published_at,
        retrieved_at=now,
        last_checked_at=now,
        raw_description=clean_desc,
        content_hash=c_hash,
        is_active=True,
        review_status="pending_review",
    )
    db.add(posting)
    await db.flush()

    company = (
        await db.execute(select(Company).where(Company.id == company_id, Company.team_id == team_id))
    ).scalar_one_or_none()

    extracted = extract_responsibilities_from_text(clean_desc)
    created_resps: List[JobResponsibility] = []

    for item in extracted:
        ev_hash = _content_hash("job_posting", str(posting.id), item["quoted_passage"])
        ev = Evidence(
            team_id=team_id,
            company_id=company_id,
            source_url=posting.posting_url or (company.website if company else "manual://job-posting"),
            evidence_title=f"Job Posting: {posting.title}",
            source_type="job_posting",
            publisher=company.name if company else None,
            published_at=posting.published_at,
            page_title=posting.title,
            page_type="careers",
            finding_category="operational_workflow",
            confidence_level=item["confidence_level"],
            evidence_level=item["evidence_level"],
            workflow_name=item["workflow_category"],
            research_notes=item["relevance_explanation"],
            is_contradictory=False,
            observed_fact=f"{item['action_performed']} (from posting: {posting.title})",
            excerpt=item["quoted_passage"],
            extraction_method=f"job_posting_{ats_provider}",
            verification_status="observed",
            content_hash=ev_hash,
            observed_at=now,
        )
        db.add(ev)
        await db.flush()

        resp = JobResponsibility(
            team_id=team_id,
            company_id=company_id,
            job_posting_id=posting.id,
            evidence_id=ev.id,
            quoted_passage=item["quoted_passage"],
            workflow_category=item["workflow_category"],
            action_performed=item["action_performed"],
            system_mentioned=item["system_mentioned"],
            evidence_level=item["evidence_level"],
            confidence_level=item["confidence_level"],
            relevance_explanation=item["relevance_explanation"],
            review_status="pending_review",
        )
        db.add(resp)
        created_resps.append(resp)

    # Record hiring-based buying intent signal if genuinely supported
    intent = detect_hiring_intent_signal(posting.title, clean_desc, extracted)
    if intent:
        sig_hash = _content_hash("job_intent", intent["signal_type"], posting.title, intent["supporting_excerpt"][:120])
        existing_sig = (
            await db.execute(
                select(BuyingIntentSignal).where(
                    BuyingIntentSignal.team_id == team_id,
                    BuyingIntentSignal.company_id == company_id,
                    BuyingIntentSignal.content_hash == sig_hash,
                )
            )
        ).scalar_one_or_none()
        if existing_sig is None:
            db.add(
                BuyingIntentSignal(
                    team_id=team_id,
                    company_id=company_id,
                    signal_type=intent["signal_type"],
                    source_url=posting.posting_url,
                    supporting_excerpt=intent["supporting_excerpt"],
                    published_at=posting.published_at,
                    discovered_at=now,
                    strength=intent["strength"],
                    confidence_level=intent["confidence_level"],
                    is_current=True,
                    is_relevant_to_ramain=True,
                    notes=intent["notes"],
                    content_hash=sig_hash,
                )
            )

    await db.flush()
    return posting, created_resps, True


async def fetch_job_text_from_url(url: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """SSRF-safe fetch of a manually supplied public job posting URL.

    Returns (title, text, error_message).
    """
    safe, reason = is_safe_public_url(url)
    if not safe:
        return None, None, f"Blocked unsafe URL: {reason}"

    settings = get_settings()
    try:
        async with httpx.AsyncClient(
            timeout=settings.research_request_timeout_seconds,
            follow_redirects=False,
            headers={"User-Agent": settings.research_user_agent},
        ) as client:
            resp = await client.get(url)
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = resp.headers.get("location")
                if not loc or not is_safe_public_url(loc)[0]:
                    return None, None, "Redirect target blocked by SSRF policy."
                resp = await client.get(loc)
            if resp.status_code != 200:
                return None, None, f"HTTP {resp.status_code} when fetching job URL."
            ctype = resp.headers.get("content-type", "")
            if "text/html" not in ctype and "text/plain" not in ctype and "application/json" not in ctype:
                return None, None, f"Unsupported content type: {ctype}"
            raw = resp.text[:500_000]
            soup = BeautifulSoup(raw, "html.parser")
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()
            title = (soup.title.string.strip() if soup.title and soup.title.string else "")[:300]
            text = re.sub(r"\s+", " ", soup.get_text(separator="\n")).strip()
            return title or None, text, None
    except Exception as exc:
        logger.warning(f"Failed fetching job posting URL {url}: {exc}")
        return None, None, str(exc)


async def discover_public_ats_postings(
    db: AsyncSession,
    team_id: uuid.UUID,
    company: Company,
    ats_provider: Optional[str] = None,
    board_slug: Optional[str] = None,
    max_postings: int = 15,
) -> Dict[str, Any]:
    """Discover public job postings via official Greenhouse, Lever, or Ashby public JSON APIs."""
    settings = get_settings()
    slug = (board_slug or "").strip()
    provider = (ats_provider or "").strip().lower()

    # Infer slug from company domain if not supplied
    if not slug:
        dom = (company.domain or "").lower().replace("www.", "")
        slug = dom.split(".")[0] if dom else ""

    candidates: List[Tuple[str, str]] = []
    if provider == "greenhouse" and slug:
        candidates.append(("greenhouse", f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"))
    elif provider == "lever" and slug:
        candidates.append(("lever", f"https://api.lever.co/v0/postings/{slug}?mode=json"))
    elif provider == "ashby" and slug:
        candidates.append(("ashby", f"https://api.ashbyhq.com/posting-api/job-board/{slug}"))
    elif slug:
        candidates.extend([
            ("greenhouse", f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"),
            ("lever", f"https://api.lever.co/v0/postings/{slug}?mode=json"),
            ("ashby", f"https://api.ashbyhq.com/posting-api/job-board/{slug}"),
        ])

    discovered = 0
    new_count = 0
    duties_created = 0
    matched_provider: Optional[str] = None
    errors: List[str] = []

    async with httpx.AsyncClient(
        timeout=settings.research_request_timeout_seconds,
        headers={"User-Agent": settings.research_user_agent},
    ) as client:
        for prov, api_url in candidates:
            if not is_safe_public_url(api_url)[0]:
                continue
            try:
                resp = await client.get(api_url)
                if resp.status_code != 200:
                    continue
                payload = resp.json()
                jobs: List[Dict[str, Any]] = []
                if prov == "greenhouse" and isinstance(payload, dict):
                    for j in (payload.get("jobs") or [])[:max_postings]:
                        jobs.append({
                            "title": j.get("title") or "Untitled Role",
                            "department": (j.get("departments") or [{}])[0].get("name") if j.get("departments") else None,
                            "location": (j.get("location") or {}).get("name") if isinstance(j.get("location"), dict) else None,
                            "posting_url": j.get("absolute_url"),
                            "external_job_id": str(j.get("id")) if j.get("id") else None,
                            "published_at": j.get("updated_at"),
                            "raw_description": j.get("content") or "",
                        })
                elif prov == "lever" and isinstance(payload, list):
                    for j in payload[:max_postings]:
                        cats = j.get("categories") or {}
                        jobs.append({
                            "title": j.get("text") or "Untitled Role",
                            "department": cats.get("department") or cats.get("team"),
                            "location": cats.get("location"),
                            "posting_url": j.get("hostedUrl"),
                            "external_job_id": str(j.get("id")) if j.get("id") else None,
                            "published_at": str(j.get("createdAt")) if j.get("createdAt") else None,
                            "raw_description": j.get("descriptionPlain") or j.get("description") or "",
                        })
                elif prov == "ashby" and isinstance(payload, dict):
                    for j in (payload.get("jobs") or [])[:max_postings]:
                        jobs.append({
                            "title": j.get("title") or "Untitled Role",
                            "department": j.get("department"),
                            "location": j.get("location"),
                            "posting_url": j.get("jobUrl"),
                            "external_job_id": str(j.get("id")) if j.get("id") else None,
                            "published_at": j.get("publishedAt"),
                            "raw_description": j.get("descriptionPlain") or j.get("descriptionHtml") or "",
                        })

                if not jobs:
                    continue

                matched_provider = prov
                for job in jobs:
                    if not job["raw_description"]:
                        continue
                    discovered += 1
                    _, resps, is_new = await ingest_job_posting(
                        db=db,
                        team_id=team_id,
                        company_id=company.id,
                        title=job["title"],
                        raw_description=job["raw_description"],
                        posting_url=job["posting_url"],
                        department=job["department"],
                        location=job["location"],
                        ats_provider=prov,
                        external_job_id=job["external_job_id"],
                        published_at=job["published_at"],
                    )
                    if is_new:
                        new_count += 1
                        duties_created += len(resps)
                break
            except Exception as exc:
                errors.append(f"{prov}: {exc}")

    return {
        "company_id": str(company.id),
        "ats_provider": matched_provider,
        "postings_discovered": discovered,
        "new_postings_saved": new_count,
        "responsibilities_extracted": duties_created,
        "status": "found" if matched_provider else "no_public_ats_found",
        "errors": errors,
    }
