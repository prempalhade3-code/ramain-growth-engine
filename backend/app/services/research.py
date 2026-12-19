"""Permitted public web research & Operational Problem Intelligence Engine.

Strictly separates observed factual evidence (source URL + excerpt) from AI/heuristic
interpretations (possible operational problem + RamAIn use case + confidence + missing info).
Respects robots.txt, avoids login walls/CAPTCHAs, and never scrapes LinkedIn.
"""

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.company import Company, CompanySource, Evidence, OperationalSignal, ResearchJob
from app.services.contacts import create_contact_for_company
from app.services.scoring import recalculate_lead_score

logger = get_logger(__name__)


@dataclass
class PatternRule:
    category: str
    keywords: List[str]
    possible_problem: str
    ramain_use_case: str
    confidence_level: str
    confidence_score: float


SIGNAL_RULES: List[PatternRule] = [
    PatternRule(
        category="repetitive_manual_workflows",
        keywords=[
            "manual data entry",
            "manual entry",
            "re-key",
            "rekey",
            "spreadsheet",
            "manual process",
            "manual processing",
            "manual reconciliation",
            "data reconciliation",
            "repetitive",
            "administrative workflow",
            "back-office",
            "back office",
        ],
        possible_problem="Evidence suggests staff may perform repetitive manual data entry or spreadsheet reconciliation across operational workflows.",
        ramain_use_case="Deploy RamAIn AI employees to execute repetitive UI data entry, cross-checking, and reconciliation directly inside existing software.",
        confidence_level="high",
        confidence_score=0.82,
    ),
    PatternRule(
        category="multiple_systems_portals",
        keywords=[
            "carrier portal",
            "broker portal",
            "multiple portals",
            "web portal",
            "legacy system",
            "legacy software",
            "mainframe",
            "as400",
            "disparate systems",
            "multiple systems",
            "third-party portal",
            "without api",
            "no api",
            "citrix",
            "portal login",
        ],
        possible_problem="Operations appear to span multiple external portals or legacy software lacking modern API integrations.",
        ramain_use_case="Use RamAIn computer-use agents to navigate broker, carrier, or vendor portals and transfer structured records without replacing legacy systems.",
        confidence_level="high",
        confidence_score=0.85,
    ),
    PatternRule(
        category="document_heavy_processes",
        keywords=[
            "claims processing",
            "underwriting",
            "acord",
            "policy application",
            "submission intake",
            "supplier invoice",
            "accounts payable",
            "invoice processing",
            "three-way match",
            "3-way match",
            "loan processing",
            "mortgage servicing",
            "prior authorization",
            "revenue cycle",
            "eob",
            "pdf",
            "document processing",
        ],
        possible_problem="High-volume document intake (applications, claims, invoices, or loan files) likely requires manual extraction and system entry.",
        ramain_use_case="Automate document intake, field extraction, and portal/ERP submission workflows end-to-end with human-in-the-loop review.",
        confidence_level="high",
        confidence_score=0.84,
    ),
    PatternRule(
        category="operational_hiring",
        keywords=[
            "claims processor",
            "claims specialist",
            "underwriting assistant",
            "operations coordinator",
            "operations specialist",
            "data entry",
            "accounts payable specialist",
            "billing specialist",
            "loan processor",
            "intake coordinator",
            "administrative assistant",
        ],
        possible_problem="Active or listed operational hiring suggests manual headcount scaling to keep up with repetitive workflow volume.",
        ramain_use_case="Augment existing operations teams with RamAIn AI employees so staff focus on exceptions and customer service instead of routine keying.",
        confidence_level="medium",
        confidence_score=0.72,
    ),
    PatternRule(
        category="high_volume_operations",
        keywords=[
            "thousands of",
            "millions of",
            "high volume",
            "high-volume",
            "daily volume",
            "turnaround time",
            "backlog",
            "sla",
            "nationwide",
            "multi-state",
        ],
        possible_problem="Scale indicators suggest meaningful transaction throughput where small manual delays compound operational costs.",
        ramain_use_case="Reduce workflow cycle times and backlogs across high-volume operational queues without engineering integration projects.",
        confidence_level="medium",
        confidence_score=0.68,
    ),
]

CANDIDATE_PATHS = ["/about", "/about-us", "/services", "/solutions", "/careers", "/jobs", "/case-studies", "/leadership", "/team"]

TITLE_PATTERN = re.compile(
    r"\b(Chief Operating Officer|Chief Information Officer|Chief Technology Officer|COO|CIO|CTO|"
    r"VP of Operations|VP of Finance|Head of Operations|Head of Underwriting|"
    r"Head of Insurance Operations|Head of Accounts Payable|Head of Automation|"
    r"Director of Operations|Founder|CEO)\b",
    re.IGNORECASE,
)


def classify_page_type(url: str) -> str:
    path = urlparse(url).path.lower()
    if path in {"", "/"}:
        return "homepage"
    if "career" in path or "job" in path:
        return "careers"
    if "case" in path or "customer" in path:
        return "case_study"
    if "leader" in path or "team" in path or "executive" in path:
        return "leadership"
    if "about" in path:
        return "about"
    if "service" in path or "solution" in path or "platform" in path:
        return "services"
    if "doc" in path or "help" in path:
        return "docs"
    return "general"


def extract_clean_sentences(html: str) -> Tuple[str, List[str]]:
    """Extract readable title and clean text sentences from HTML."""
    soup = BeautifulSoup(html, "lxml")
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    for tag in soup(["script", "style", "noscript", "svg", "footer"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    sentences: List[str] = []
    for line in lines:
        if len(line) < 25:
            continue
        # Split long paragraphs into crisp sentences
        parts = re.split(r"(?<=[.!?])\s+", line)
        for p in parts:
            p = p.strip()
            if 25 <= len(p) <= 450:
                sentences.append(p)
    return title, sentences


def discover_internal_links(base_url: str, html: str, limit: int = 5) -> List[str]:
    """Find relevant permitted same-domain public links (about, services, careers, leadership)."""
    soup = BeautifulSoup(html, "lxml")
    base_host = urlparse(base_url).netloc.lower()
    found: List[str] = []
    seen = {base_url.rstrip("/")}

    priority_terms = ("about", "service", "solution", "career", "job", "case", "leader", "team")
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        full = urljoin(base_url, href).split("#")[0].rstrip("/")
        parsed = urlparse(full)
        if parsed.netloc.lower() != base_host:
            continue
        if full in seen:
            continue
        if any(term in parsed.path.lower() for term in priority_terms):
            seen.add(full)
            found.append(full)
            if len(found) >= limit:
                break

    # Fall back to common candidate paths if few navigation links found
    for suffix in CANDIDATE_PATHS:
        if len(found) >= limit:
            break
        candidate = urljoin(base_url, suffix).rstrip("/")
        if candidate not in seen:
            seen.add(candidate)
            found.append(candidate)

    return found


def extract_public_leadership_contacts(html: str) -> List[Tuple[str, str]]:
    """Extract explicitly published (name, title) pairs from a company's own leadership page."""
    soup = BeautifulSoup(html, "lxml")
    results: List[Tuple[str, str]] = []
    seen = set()

    for block in soup.find_all(["div", "li", "article", "section"]):
        text = re.sub(r"\s+", " ", block.get_text(" | ", strip=True))
        if len(text) > 180 or "|" not in text:
            continue
        match = TITLE_PATTERN.search(text)
        if not match:
            continue
        segments = [seg.strip() for seg in text.split("|") if seg.strip()]
        if len(segments) >= 2:
            name_cand = segments[0]
            title_cand = match.group(0)
            # Basic sanity check: 2-4 capitalized words for a person's name
            words = name_cand.split()
            if 2 <= len(words) <= 4 and all(w[0].isupper() for w in words if w.isalpha()):
                key = (name_cand.lower(), title_cand.lower())
                if key not in seen:
                    seen.add(key)
                    results.append((name_cand, title_cand))
        if len(results) >= 5:
            break

    return results


async def _can_fetch_url(client: httpx.AsyncClient, base_url: str, target_url: str, user_agent: str) -> bool:
    """Check robots.txt politely; allow if robots.txt is absent (404), respect explicit Disallow."""
    robots_url = urljoin(base_url, "/robots.txt")
    try:
        resp = await client.get(robots_url, timeout=5.0)
        if resp.status_code != 200:
            return True
        rp = RobotFileParser()
        rp.parse(resp.text.splitlines())
        return rp.can_fetch(user_agent, target_url)
    except Exception:
        return True


def analyze_sentences_for_signals(
    sentences: List[str],
    source_url: str,
    page_type: str,
) -> List[Dict[str, object]]:
    """Match observed sentences against operational workflow rules without fabrication."""
    matches: List[Dict[str, object]] = []
    used_categories_for_page = set()

    for sentence in sentences:
        low = sentence.lower()
        for rule in SIGNAL_RULES:
            if rule.category in used_categories_for_page:
                continue
            hit = next((kw for kw in rule.keywords if kw in low), None)
            if hit:
                used_categories_for_page.add(rule.category)
                matches.append(
                    {
                        "source_url": source_url,
                        "page_type": page_type,
                        "observed_fact": f"Public {page_type} page mentions '{hit}'.",
                        "excerpt": sentence,
                        "signal_category": rule.category,
                        "possible_problem": rule.possible_problem,
                        "ramain_use_case": rule.ramain_use_case,
                        "confidence_level": rule.confidence_level,
                        "confidence_score": rule.confidence_score,
                    }
                )
    return matches


async def _optional_llm_synthesis(
    company_name: str,
    excerpts: List[str],
) -> Optional[List[Dict[str, str]]]:
    """Optionally enrich interpretation when OPENAI_API_KEY is configured."""
    settings = get_settings()
    if not settings.openai_api_key or not excerpts:
        return None
    prompt = (
        f"You are analyzing public website excerpts for {company_name} on behalf of RamAIn "
        "(AI employees that operate computer UIs and legacy software). "
        "Based ONLY on the excerpts below, return a JSON array of up to 2 objects with keys: "
        "signal_category, possible_problem, ramain_use_case, missing_information. "
        "Do not invent facts not supported by the text.\n\nExcerpts:\n"
        + "\n".join(f"- {e}" for e in excerpts[:10])
    )
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={
                    "model": settings.openai_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.2,
                },
            )
            if resp.status_code != 200:
                return None
            content = resp.json()["choices"][0]["message"]["content"]
            start = content.find("[")
            end = content.rfind("]")
            if start != -1 and end != -1:
                parsed = json.loads(content[start : end + 1])
                if isinstance(parsed, list):
                    return parsed
    except Exception as exc:
        logger.warning(f"Optional LLM synthesis skipped: {exc}")
    return None


async def run_company_research(
    db: AsyncSession,
    team_id: uuid.UUID,
    company_id: uuid.UUID,
    actor_user_id: Optional[uuid.UUID] = None,
    job_id: Optional[uuid.UUID] = None,
) -> ResearchJob:
    """Execute public website research, store observed evidence and operational signals, and rescore."""
    settings = get_settings()
    comp_res = await db.execute(
        select(Company).where(Company.id == company_id, Company.team_id == team_id)
    )
    company = comp_res.scalar_one()

    if job_id:
        job_res = await db.execute(select(ResearchJob).where(ResearchJob.id == job_id))
        job = job_res.scalar_one()
    else:
        job = ResearchJob(
            team_id=team_id,
            company_id=company.id,
            triggered_by=actor_user_id,
            status="running",
            started_at=datetime.now(timezone.utc),
        )
        db.add(job)
        await db.flush()

    job.status = "running"
    job.started_at = job.started_at or datetime.now(timezone.utc)
    company.research_status = "running"
    await db.flush()

    pages_crawled = 0
    evidence_created = 0
    signals_created = 0
    observed_excerpts: List[str] = []
    crawled_page_types = set()

    try:
        headers = {"User-Agent": settings.research_user_agent}
        async with httpx.AsyncClient(
            headers=headers,
            follow_redirects=True,
            timeout=float(settings.research_request_timeout_seconds),
        ) as client:
            if settings.research_respect_robots_txt:
                allowed = await _can_fetch_url(client, company.website, company.website, settings.research_user_agent)
                if not allowed:
                    raise PermissionError(f"robots.txt disallows crawling {company.website}")

            urls_to_visit: List[str] = [company.website]
            home_resp = await client.get(company.website)
            if home_resp.status_code in {401, 403}:
                raise PermissionError(f"Access restricted (HTTP {home_resp.status_code}) on {company.website}")

            if home_resp.status_code < 400 and "text/html" in home_resp.headers.get("content-type", ""):
                discovered = discover_internal_links(
                    company.website,
                    home_resp.text,
                    limit=max(0, settings.research_max_pages_per_company - 1),
                )
                urls_to_visit.extend(discovered)

            for idx, url in enumerate(urls_to_visit[: settings.research_max_pages_per_company]):
                if idx == 0:
                    resp = home_resp
                else:
                    if settings.research_respect_robots_txt:
                        ok = await _can_fetch_url(client, company.website, url, settings.research_user_agent)
                        if not ok:
                            continue
                    try:
                        resp = await client.get(url)
                    except httpx.HTTPError:
                        continue

                if resp.status_code >= 400 or "text/html" not in resp.headers.get("content-type", ""):
                    continue

                pages_crawled += 1
                page_type = classify_page_type(str(resp.url))
                crawled_page_types.add(page_type)
                page_title, sentences = extract_clean_sentences(resp.text)

                if page_type == "homepage" and not company.description and sentences:
                    company.description = " ".join(sentences[:2])[:600]

                # Track source URL
                db.add(
                    CompanySource(
                        team_id=team_id,
                        company_id=company.id,
                        source_type=page_type,
                        url=str(resp.url),
                        title=page_title or page_type.title(),
                    )
                )

                # Extract public leadership contacts if listed on company's own leadership/about page
                if page_type in {"leadership", "about"}:
                    for full_name, job_title in extract_public_leadership_contacts(resp.text):
                        await create_contact_for_company(
                            db=db,
                            team_id=team_id,
                            company_id=company.id,
                            full_name=full_name,
                            job_title=job_title,
                            public_profile_url=str(resp.url),
                            data_source="company_website",
                            verification_status="source_verified",
                            relevance="primary",
                            actor_user_id=actor_user_id,
                        )

                matched = analyze_sentences_for_signals(sentences, str(resp.url), page_type)
                now = datetime.now(timezone.utc)

                for item in matched:
                    excerpt = str(item["excerpt"])
                    observed_excerpts.append(excerpt)
                    content_hash = hashlib.sha256(f"{company.id}:{excerpt}".encode("utf-8")).hexdigest()

                    existing_ev = await db.execute(
                        select(Evidence).where(
                            Evidence.company_id == company.id,
                            Evidence.content_hash == content_hash,
                        )
                    )
                    ev = existing_ev.scalar_one_or_none()
                    if ev is None:
                        ev = Evidence(
                            team_id=team_id,
                            company_id=company.id,
                            research_job_id=job.id,
                            source_url=str(item["source_url"]),
                            page_type=str(item["page_type"]),
                            observed_fact=str(item["observed_fact"]),
                            excerpt=excerpt,
                            extraction_method="http_bs4",
                            content_hash=content_hash,
                            observed_at=now,
                        )
                        db.add(ev)
                        await db.flush()
                        evidence_created += 1

                    db.add(
                        OperationalSignal(
                            team_id=team_id,
                            company_id=company.id,
                            evidence_id=ev.id,
                            signal_category=str(item["signal_category"]),
                            possible_problem=str(item["possible_problem"]),
                            ramain_use_case=str(item["ramain_use_case"]),
                            confidence_level=str(item["confidence_level"]),
                            confidence_score=float(item["confidence_score"]),
                            analysis_method="deterministic_nlp",
                            missing_information="Requires discovery call to confirm daily workflow volume and exact UI systems.",
                            analyzed_at=now,
                        )
                    )
                    signals_created += 1

        # Optional LLM enhancement when API key is explicitly provided
        llm_items = await _optional_llm_synthesis(company.name, observed_excerpts)
        if llm_items:
            now = datetime.now(timezone.utc)
            for item in llm_items:
                if not isinstance(item, dict) or not item.get("possible_problem"):
                    continue
                db.add(
                    OperationalSignal(
                        team_id=team_id,
                        company_id=company.id,
                        signal_category=str(item.get("signal_category", "repetitive_manual_workflows"))[:80],
                        possible_problem=str(item["possible_problem"]),
                        ramain_use_case=str(item.get("ramain_use_case", "Evaluate RamAIn UI automation fit.")),
                        confidence_level="medium",
                        confidence_score=0.65,
                        analysis_method="llm_assisted",
                        missing_information=str(item.get("missing_information", "Verify directly with operations leadership.")),
                        analyzed_at=now,
                    )
                )
                signals_created += 1

        missing_info: List[str] = []
        if "careers" not in crawled_page_types:
            missing_info.append("No accessible public careers/jobs page found to assess operational hiring.")
        if signals_created == 0:
            missing_info.append("No explicit mentions of portals, manual entry, or document queues found on crawled public pages.")

        company.research_status = "completed"
        company.last_researched_at = datetime.now(timezone.utc)
        job.status = "completed"
        job.pages_crawled = pages_crawled
        job.evidence_found = evidence_created
        job.signals_found = signals_created
        job.missing_information = missing_info
        job.completed_at = datetime.now(timezone.utc)
        await db.flush()

        await recalculate_lead_score(db=db, team_id=team_id, company_id=company.id, actor_user_id=actor_user_id)
        return job

    except Exception as exc:
        company.research_status = "failed"
        job.status = "failed"
        job.pages_crawled = pages_crawled
        job.error_message = str(exc)
        job.completed_at = datetime.now(timezone.utc)
        await db.flush()
        return job
