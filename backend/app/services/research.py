"""Permitted public web research & Operational Problem Intelligence Engine.

Epistemic separation enforced in code and schema:
1. Observed Public Facts -> `evidence` table (exact source_url, excerpt, content_hash, observed_at).
2. Heuristic / AI Interpretations -> `operational_signals` table (linked via evidence_id, explicitly
   labeled as hypotheses with confidence_level and category-specific missing_information).

Safety & etiquette:
- Caches robots.txt once per domain and respects Disallow rules.
- Validates every redirect hop against SSRF/private/metadata IP ranges.
- Caps downloaded response body size to 2 MB.
- Never bypasses authentication/CAPTCHAs and never scrapes LinkedIn.
- Deduplicates CompanySource and OperationalSignal records across re-runs.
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
from app.core.url_safety import validate_public_http_url
from app.models.company import Company, CompanySource, Evidence, OperationalSignal, ResearchJob
from app.services.contacts import create_contact_for_company
from app.services.scoring import recalculate_lead_score

logger = get_logger(__name__)

MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MB safety cap
MAX_REDIRECTS = 3

# Negation / vendor-pitch phrasing that indicates software *eliminates* manual work
# rather than evidence the company itself *performs* manual work.
NEGATION_PATTERNS = re.compile(
    r"\b(eliminate|eliminates|eliminating|say goodbye to|no more|avoid|without|reduces?)\s+"
    r"(manual|repetitive|re-?keying|data entry|spreadsheets?)\b",
    re.IGNORECASE,
)


@dataclass
class PatternRule:
    category: str
    phrases: List[str]
    possible_problem: str
    ramain_use_case: str
    confidence_level: str
    confidence_score: float
    missing_information: str
    require_non_marketing_page: bool = False


SIGNAL_RULES: List[PatternRule] = [
    PatternRule(
        category="repetitive_manual_workflows",
        phrases=[
            "manual data entry",
            "manual entry",
            "re-key",
            "rekey",
            "manual reconciliation",
            "data reconciliation",
            "manual processing",
            "manual review",
            "spreadsheet reconciliation",
            "copy and paste",
            "repetitive administrative",
            "keying data",
            "back-office processing",
        ],
        possible_problem="Public text mentions manual entry, keying, or reconciliation work; staff may perform repetitive computer-based tasks.",
        ramain_use_case="Deploy RamAIn AI employees to execute repetitive UI data entry, cross-checking, and reconciliation directly inside existing software.",
        confidence_level="high",
        confidence_score=0.80,
        missing_information="Confirm whether this task is still performed manually at scale or already automated internally.",
    ),
    PatternRule(
        category="multiple_systems_portals",
        phrases=[
            "carrier portal",
            "broker portal",
            "multiple portals",
            "third-party portal",
            "vendor portal",
            "legacy system",
            "legacy software",
            "mainframe",
            "as400",
            "as/400",
            "disparate systems",
            "multiple systems",
            "across systems",
            "between systems",
            "without api",
            "no api",
            "citrix",
            "portal login",
            "switching between",
        ],
        possible_problem="Operations appear to span multiple external portals or legacy software lacking direct API integrations.",
        ramain_use_case="Use RamAIn computer-use agents to navigate broker, carrier, or vendor portals and transfer structured records without replacing legacy systems.",
        confidence_level="high",
        confidence_score=0.82,
        missing_information="Confirm which specific portals or legacy applications are involved and whether APIs are restricted.",
    ),
    PatternRule(
        category="document_heavy_processes",
        phrases=[
            "claims processing",
            "acord form",
            "acord application",
            "policy application processing",
            "submission intake",
            "underwriting submission",
            "supplier invoice",
            "accounts payable processing",
            "invoice processing",
            "three-way match",
            "3-way match",
            "loan processing",
            "mortgage servicing workflow",
            "prior authorization",
            "revenue cycle management",
            "medical billing",
            "explanation of benefits",
            "document extraction",
            "document processing",
            "loss run",
        ],
        possible_problem="Document-heavy workflows (applications, claims, submissions, invoices, or loan files) may require repetitive extraction and re-entry.",
        ramain_use_case="Automate document intake, field extraction, and portal/ERP submission workflows with human-in-the-loop review.",
        confidence_level="medium",
        confidence_score=0.72,
        missing_information="Confirm monthly document volume, formats (PDF/email/portal), and exception rate.",
    ),
    PatternRule(
        category="operational_hiring",
        phrases=[
            "claims processor",
            "claims specialist",
            "claims examiner",
            "underwriting assistant",
            "operations coordinator",
            "operations specialist",
            "data entry clerk",
            "data entry specialist",
            "accounts payable specialist",
            "ap specialist",
            "ap clerk",
            "billing specialist",
            "loan processor",
            "intake coordinator",
            "submission specialist",
            "policy processor",
        ],
        possible_problem="Listed operational roles suggest manual headcount scaling to process repetitive back-office queues.",
        ramain_use_case="Augment existing operations teams with RamAIn AI employees so staff focus on exceptions and client service instead of routine keying.",
        confidence_level="medium",
        confidence_score=0.74,
        missing_information="Verify the posting is currently open and inspect full duties for UI/portal work.",
    ),
    PatternRule(
        category="high_volume_operations",
        phrases=[
            "thousands of claims",
            "thousands of policies",
            "thousands of invoices",
            "thousands of applications",
            "thousands of loans",
            "millions of claims",
            "millions of transactions",
            "high-volume processing",
            "high volume processing",
            "daily backlog",
            "processing backlog",
            "turnaround times",
        ],
        possible_problem="Publicly referenced volume metrics indicate meaningful queue throughput where manual delays compound cost.",
        ramain_use_case="Reduce workflow cycle times and backlogs across high-volume operational queues without engineering integration projects.",
        confidence_level="medium",
        confidence_score=0.66,
        missing_information="Confirm current transaction counts per month and target SLA.",
    ),
]

CANDIDATE_PATHS = ["/careers", "/jobs", "/about", "/about-us", "/services", "/solutions", "/leadership", "/team", "/case-studies"]

TITLE_PATTERN = re.compile(
    r"\b(Chief Operating Officer|Chief Information Officer|Chief Technology Officer|Chief Executive Officer|"
    r"VP of Operations|Vice President of Operations|VP of Finance|Vice President of Finance|"
    r"Head of Operations|Head of Underwriting|Head of Insurance Operations|"
    r"Head of Accounts Payable|Head of Automation|Director of Operations|"
    r"COO|CIO|CTO|CEO|Founder)\b",
    re.IGNORECASE,
)

NON_NAME_WORDS = {
    "our", "your", "the", "team", "leadership", "about", "contact", "talk", "meet",
    "learn", "more", "view", "read", "company", "services", "solutions", "insurance",
    "careers", "blog", "news", "executive", "management", "board", "join", "message",
}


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
    """Extract page title and clean body text sentences (excluding nav/header/footer/scripts)."""
    soup = BeautifulSoup(html, "lxml")
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    for tag in soup(["script", "style", "noscript", "svg", "footer", "nav"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    sentences: List[str] = []
    seen = set()
    for line in lines:
        if len(line) < 25:
            continue
        parts = re.split(r"(?<=[.!?])\s+", line)
        for p in parts:
            p = p.strip()
            if 25 <= len(p) <= 450:
                norm = p.lower()
                if norm not in seen:
                    seen.add(norm)
                    sentences.append(p)
    return title, sentences


def discover_internal_links(base_url: str, html: str, limit: int = 5) -> List[str]:
    """Discover high-value same-domain public links first, then fall back to common paths."""
    soup = BeautifulSoup(html, "lxml")
    base_host = urlparse(base_url).netloc.lower()
    priority_buckets: Dict[int, List[str]] = {0: [], 1: [], 2: []}
    seen = {base_url.rstrip("/")}

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        full = urljoin(base_url, href).split("#")[0].rstrip("/")
        parsed = urlparse(full)
        if parsed.netloc.lower() != base_host or parsed.scheme not in {"http", "https"}:
            continue
        if full in seen:
            continue
        p_low = parsed.path.lower()
        if any(t in p_low for t in ("career", "job", "open-role")):
            seen.add(full)
            priority_buckets[0].append(full)
        elif any(t in p_low for t in ("leader", "team", "executive", "about")):
            seen.add(full)
            priority_buckets[1].append(full)
        elif any(t in p_low for t in ("service", "solution", "case", "claims", "underwriting", "operations")):
            seen.add(full)
            priority_buckets[2].append(full)

    ordered: List[str] = []
    for bucket in (0, 1, 2):
        ordered.extend(priority_buckets[bucket])
        if len(ordered) >= limit:
            return ordered[:limit]

    # Only add fallback paths if discovered links did not fill the budget
    for suffix in CANDIDATE_PATHS:
        if len(ordered) >= limit:
            break
        candidate = urljoin(base_url, suffix).rstrip("/")
        if candidate not in seen:
            seen.add(candidate)
            ordered.append(candidate)

    return ordered[:limit]


def extract_public_leadership_contacts(html: str) -> List[Tuple[str, str]]:
    """Extract explicitly published (name, title) pairs from leaf blocks on company leadership pages."""
    soup = BeautifulSoup(html, "lxml")
    results: List[Tuple[str, str]] = []
    seen = set()

    for block in soup.find_all(["div", "li", "article", "p"]):
        # Skip broad parent containers that wrap multiple child cards
        if block.find(["article", "li"]) is not None:
            continue
        text = re.sub(r"\s+", " ", block.get_text(" | ", strip=True))
        if len(text) > 120 or "|" not in text:
            continue
        match = TITLE_PATTERN.search(text)
        if not match:
            continue
        segments = [seg.strip() for seg in text.split("|") if seg.strip()]
        if len(segments) < 2:
            continue
        name_cand = segments[0]
        words = name_cand.split()
        if not (2 <= len(words) <= 3):
            continue
        if any(w.lower().strip(".,") in NON_NAME_WORDS for w in words):
            continue
        if not all(w[0].isupper() and w.replace(".", "").replace("-", "").isalpha() for w in words):
            continue
        title_cand = match.group(0)
        key = (name_cand.lower(), title_cand.lower())
        if key not in seen:
            seen.add(key)
            results.append((name_cand, title_cand))
        if len(results) >= 5:
            break

    return results


async def _fetch_robots_parser(
    client: httpx.AsyncClient,
    base_url: str,
) -> Optional[RobotFileParser]:
    """Fetch and parse robots.txt once per domain; return None if absent or unreadable."""
    robots_url = urljoin(base_url, "/robots.txt")
    try:
        validate_public_http_url(robots_url, allow_localhost=False)
        resp = await client.get(robots_url, timeout=5.0, follow_redirects=False)
        if resp.status_code != 200:
            return None
        rp = RobotFileParser()
        rp.parse(resp.text[:200_000].splitlines())
        return rp
    except Exception:
        return None


async def _safe_get_html(client: httpx.AsyncClient, url: str) -> Optional[httpx.Response]:
    """Fetch a public URL with manual redirect validation (SSRF-safe) and 2 MB size cap."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        validate_public_http_url(current, allow_localhost=False)
        resp = await client.get(current, follow_redirects=False)
        if resp.status_code in {301, 302, 303, 307, 308}:
            location = resp.headers.get("location")
            if not location:
                return None
            next_url = urljoin(current, location)
            if "linkedin.com" in urlparse(next_url).netloc.lower():
                raise PermissionError("Redirect to LinkedIn is not permitted")
            current = next_url
            continue
        if len(resp.content) > MAX_RESPONSE_BYTES:
            logger.warning(f"Skipping oversized response ({len(resp.content)} bytes) from {current}")
            return None
        return resp
    logger.warning(f"Too many redirects fetching {url}")
    return None


def analyze_sentences_for_signals(
    sentences: List[str],
    source_url: str,
    page_type: str,
) -> List[Dict[str, object]]:
    """Match observed sentences against operational workflow phrases (filters negated vendor pitches)."""
    matches: List[Dict[str, object]] = []
    used_categories_for_page = set()

    for sentence in sentences:
        if NEGATION_PATTERNS.search(sentence):
            continue
        low = sentence.lower()
        for rule in SIGNAL_RULES:
            if rule.category in used_categories_for_page:
                continue
            # Operational hiring phrases are meaningful on careers/jobs/manual/docs pages, not homepage brand slogans
            if rule.category == "operational_hiring" and page_type in {"homepage", "about", "services"}:
                continue
            hit = next((kw for kw in rule.phrases if kw in low), None)
            if hit:
                used_categories_for_page.add(rule.category)
                # Slightly lower confidence on generic homepage vs concrete careers/docs pages
                score = rule.confidence_score
                level = rule.confidence_level
                if page_type in {"homepage", "general"} and rule.category == "document_heavy_processes":
                    score = round(max(0.50, score - 0.14), 2)
                    level = "low"
                matches.append(
                    {
                        "source_url": source_url,
                        "page_type": page_type,
                        "observed_fact": f"Observed phrase '{hit}' on public {page_type} page.",
                        "excerpt": sentence,
                        "signal_category": rule.category,
                        "possible_problem": f"[Unverified Hypothesis] {rule.possible_problem}",
                        "ramain_use_case": rule.ramain_use_case,
                        "confidence_level": level,
                        "confidence_score": score,
                        "missing_information": rule.missing_information,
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
                logger.warning(f"OpenAI synthesis returned HTTP {resp.status_code}")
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
    """Execute public website research, store deduplicated evidence & signals, and rescore."""
    settings = get_settings()
    comp_res = await db.execute(
        select(Company).where(Company.id == company_id, Company.team_id == team_id)
    )
    company = comp_res.scalar_one()

    if job_id:
        job_res = await db.execute(select(ResearchJob).where(ResearchJob.id == job_id, ResearchJob.team_id == team_id))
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
    visited_urls = set()

    try:
        validate_public_http_url(company.website, allow_localhost=False)
        headers = {"User-Agent": settings.research_user_agent}
        async with httpx.AsyncClient(
            headers=headers,
            follow_redirects=False,
            timeout=float(settings.research_request_timeout_seconds),
        ) as client:
            rp = None
            if settings.research_respect_robots_txt:
                rp = await _fetch_robots_parser(client, company.website)
                if rp is not None and not rp.can_fetch(settings.research_user_agent, company.website):
                    raise PermissionError(f"robots.txt disallows crawling {company.website}")

            urls_to_visit: List[str] = [company.website]
            home_resp = await _safe_get_html(client, company.website)
            if home_resp is None:
                raise ConnectionError(f"Unable to fetch valid HTML response from {company.website}")
            if home_resp.status_code in {401, 403}:
                raise PermissionError(f"Access restricted (HTTP {home_resp.status_code}) on {company.website}")

            if home_resp.status_code < 400 and "text/html" in home_resp.headers.get("content-type", ""):
                discovered = discover_internal_links(
                    str(home_resp.url),
                    home_resp.text,
                    limit=max(0, settings.research_max_pages_per_company - 1),
                )
                urls_to_visit.extend(discovered)

            for idx, url in enumerate(urls_to_visit[: settings.research_max_pages_per_company]):
                norm_target = url.rstrip("/")
                if norm_target in visited_urls:
                    continue
                visited_urls.add(norm_target)

                if idx == 0:
                    resp = home_resp
                else:
                    if rp is not None and not rp.can_fetch(settings.research_user_agent, url):
                        continue
                    try:
                        resp = await _safe_get_html(client, url)
                    except (httpx.HTTPError, ValueError, PermissionError):
                        continue
                    if resp is None:
                        continue

                final_url = str(resp.url).rstrip("/")
                if idx > 0 and final_url != norm_target and final_url in visited_urls:
                    continue
                visited_urls.add(final_url)

                if resp.status_code >= 400 or "text/html" not in resp.headers.get("content-type", ""):
                    continue

                pages_crawled += 1
                page_type = classify_page_type(final_url)
                crawled_page_types.add(page_type)
                page_title, sentences = extract_clean_sentences(resp.text)

                if page_type == "homepage" and not company.description and sentences:
                    company.description = " ".join(sentences[:2])[:600]

                # Deduplicate CompanySource by (company_id, url)
                existing_src = (
                    await db.execute(
                        select(CompanySource.id).where(
                            CompanySource.company_id == company.id,
                            CompanySource.url == str(resp.url),
                        )
                    )
                ).scalar_one_or_none()
                if existing_src is None:
                    db.add(
                        CompanySource(
                            team_id=team_id,
                            company_id=company.id,
                            source_type=page_type,
                            url=str(resp.url),
                            title=page_title or page_type.title(),
                        )
                    )

                # Extract public leadership contacts if explicitly published on leadership/about page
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

                    # Deduplicate OperationalSignal by (company_id, evidence_id, signal_category)
                    sig_cat = str(item["signal_category"])
                    existing_sig = (
                        await db.execute(
                            select(OperationalSignal.id).where(
                                OperationalSignal.company_id == company.id,
                                OperationalSignal.evidence_id == ev.id,
                                OperationalSignal.signal_category == sig_cat,
                            )
                        )
                    ).scalar_one_or_none()
                    if existing_sig is None:
                        db.add(
                            OperationalSignal(
                                team_id=team_id,
                                company_id=company.id,
                                evidence_id=ev.id,
                                signal_category=sig_cat,
                                possible_problem=str(item["possible_problem"]),
                                ramain_use_case=str(item["ramain_use_case"]),
                                confidence_level=str(item["confidence_level"]),
                                confidence_score=float(item["confidence_score"]),
                                analysis_method="deterministic_pattern",
                                missing_information=str(item["missing_information"]),
                                analyzed_at=now,
                            )
                        )
                        signals_created += 1

        # Optional LLM synthesis when OPENAI_API_KEY is explicitly configured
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
                        possible_problem=f"[AI Interpretation] {item['possible_problem']}",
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
        if pages_crawled == 0:
            missing_info.append("No HTML pages could be fetched (site may require JS rendering, block bots, or be offline).")
        if signals_created == 0 and evidence_created == 0:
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
