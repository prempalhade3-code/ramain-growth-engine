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

import asyncio
import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.url_safety import validate_public_http_url
from app.integrations.sec_edgar.adapter import SUBMISSIONS_URL
from app.integrations.wikidata.adapter import WikidataAdapter
from app.models.auth import ScoringConfig
from app.models.company import Company, CompanySource, Evidence, OperationalSignal, ResearchJob
from app.models.crm import Lead
from app.services.contacts import create_contact_for_company
from app.services.research_intelligence import (
    DUTY_ACTION_VERBS,
    analyze_page_for_workflows_and_evidence,
    build_research_profile_and_conclusion,
    build_workflow_opportunity,
    compute_research_fit_score,
)
from app.services.multi_source_research import run_multi_source_discovery, verify_evidence_across_sources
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

MARKETING_NOISE_PATTERNS = re.compile(
    r"\b(cookie policy|privacy policy|terms of (use|service)|all rights reserved|"
    r"subscribe to our newsletter|accept cookies|manage preferences|follow us on|"
    r"equal opportunity employer)\b",
    re.IGNORECASE,
)

ATS_DOMAINS: Tuple[str, ...] = (
    "myworkdayjobs.com",
    "workday.com",
    "greenhouse.io",
    "boards.greenhouse.io",
    "lever.co",
    "jobs.lever.co",
    "icims.com",
    "bamboohr.com",
    "paylocity.com",
    "ultipro.com",
    "adp.com",
    "smartrecruiters.com",
    "jobvite.com",
)

NEGATIVE_EVIDENCE_RULES: List[Tuple[str, str, str, int]] = [
    (
        "fully automated straight-through",
        "Company publicly states workflows are already fully automated straight-through.",
        "already_automated",
        20,
    ),
    (
        "100% straight-through processing",
        "Company claims 100% straight-through processing, reducing manual UI automation need.",
        "already_automated",
        20,
    ),
    (
        "api-first headless",
        "Platform describes itself as API-first headless, indicating lower reliance on legacy UI portals.",
        "api_first_stack",
        12,
    ),
    (
        "we are an ai automation platform",
        "Entity appears to be an AI automation vendor rather than an operations buyer.",
        "competitor_or_vendor",
        30,
    ),
    (
        "we build rpa software",
        "Entity appears to build RPA/automation software (potential competitor/partner, not ICP buyer).",
        "competitor_or_vendor",
        30,
    ),
    (
        "robotic process automation platform",
        "Page positions the company as an RPA platform provider rather than an end-user operator.",
        "competitor_or_vendor",
        30,
    ),
    (
        "autonomous ai employees",
        "Direct competitor phrasing matching RamAIn's own product category.",
        "competitor_or_vendor",
        35,
    ),
]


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
            "keying into",
            "manual handoff",
            "back-office processing",
            "compliance reporting",
            "audit preparation",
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
            "between portals",
            "multiple legacy",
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
            "claims intake",
            "policy administration",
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
            "pdf forms",
            "email attachments",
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

CANDIDATE_PATHS = [
    "/careers",
    "/jobs",
    "/leadership",
    "/our-team",
    "/executive-leadership",
    "/about",
    "/about-us",
    "/operations",
    "/claims",
    "/underwriting",
    "/policy-administration",
    "/finance",
    "/accounts-payable",
    "/compliance",
    "/procurement",
    "/investors",
    "/annual-report",
    "/technology",
    "/services",
    "/solutions",
    "/case-studies",
]

TITLE_PATTERN = re.compile(
    r"\b(Chief Operating Officer|Chief Information Officer|Chief Technology Officer|Chief Executive Officer|"
    r"VP of Operations|Vice President of Operations|VP of Finance|Vice President of Finance|"
    r"VP of Finance Operations|Director of Finance Operations|VP of Claims|Head of Claims|"
    r"Head of Operations|Head of Business Operations|Head of Transformation|"
    r"Head of Underwriting|Head of Insurance Operations|Head of Policy Administration|"
    r"Head of Accounts Payable|Head of Automation|Head of Compliance|Director of Operations|"
    r"COO|CIO|CTO|CEO|Founder)\b",
    re.IGNORECASE,
)

NON_NAME_WORDS = {
    "our", "your", "the", "team", "leadership", "about", "contact", "talk", "meet",
    "learn", "more", "view", "read", "company", "services", "solutions", "insurance",
    "careers", "blog", "news", "executive", "management", "board", "join", "message",
    "privacy", "cookie", "terms", "global", "claims", "underwriting", "operations",
    "finance", "group", "corp", "holdings", "partners", "solutions", "digital",
    "customer", "client", "portal", "login", "support", "resources", "insights",
    "explore", "discover", "request", "schedule", "download", "submit", "copyright",
}


def classify_page_type(url: str) -> str:
    path = urlparse(url).path.lower()
    if path in {"", "/", "/us-en", "/us-en/", "/en-us", "/en-us/", "/en", "/en/"}:
        return "homepage"
    if "career" in path or "job" in path or "open-role" in path:
        return "careers"
    if "case" in path or "customer" in path:
        return "case_study"
    if "leader" in path or "team" in path or "executive" in path or "our-people" in path:
        return "leadership"
    if "claim" in path:
        return "claims"
    if "underwrit" in path:
        return "underwriting"
    if "operation" in path or "policy-admin" in path:
        return "operations"
    if "finance" in path or "accounts-payable" in path or "billing" in path:
        return "finance"
    if "compliance" in path:
        return "compliance"
    if "procurement" in path:
        return "procurement"
    if "investor" in path or "annual-report" in path:
        return "investors"
    if "tech" in path or "platform" in path:
        return "technology"
    if "about" in path or "who-we-are" in path:
        return "about"
    if "service" in path or "solution" in path:
        return "services"
    if "news" in path or "press" in path or "blog" in path:
        return "news"
    if "partner" in path or "integration" in path:
        return "technology"
    if "faq" in path or "help" in path or "support" in path:
        return "faq"
    if "coi" in path or "certificate" in path or "billing" in path:
        return "billing"
    if "doc" in path:
        return "docs"
    return "general"


def _is_valid_person_name(candidate: str) -> bool:
    clean = " ".join(candidate.strip().split())
    words = clean.split()
    if not (2 <= len(words) <= 3):
        return False
    if any(w.lower().strip(".,") in NON_NAME_WORDS for w in words):
        return False
    return all(w[0].isupper() and w.replace(".", "").replace("-", "").replace("'", "").isalpha() for w in words)


def extract_jsonld_artifacts(html: str) -> Dict[str, Any]:
    """Parse structured schema.org JSON-LD blocks for Organization, Person, and JobPosting facts."""
    soup = BeautifulSoup(html, "lxml")
    org_info: Dict[str, Any] = {}
    people: List[Tuple[str, str]] = []
    job_postings: List[Dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for el in node:
                walk(el)
            return
        if not isinstance(node, dict):
            return
        if "@graph" in node:
            walk(node["@graph"])
        raw_type = node.get("@type")
        types = raw_type if isinstance(raw_type, list) else ([raw_type] if raw_type else [])
        types_low = {str(t).lower() for t in types}

        if any(t in types_low for t in ("organization", "insuranceagency", "corporation", "financialservice")):
            if node.get("description") and not org_info.get("description"):
                org_info["description"] = str(node["description"]).strip()[:600]
            num_emp = node.get("numberOfEmployees")
            if isinstance(num_emp, dict):
                num_emp = num_emp.get("value")
            if num_emp and not org_info.get("employee_count"):
                try:
                    val = int(str(num_emp).replace(",", "").strip())
                    if 1 <= val <= 2_000_000:
                        org_info["employee_count"] = val
                except ValueError:
                    pass

        if "person" in types_low:
            name = str(node.get("name") or "").strip()
            job_title = str(node.get("jobTitle") or "").strip()
            if name and job_title and _is_valid_person_name(name):
                match = TITLE_PATTERN.search(job_title)
                if match:
                    people.append((name, match.group(0)))

        if "jobposting" in types_low:
            title = str(node.get("title") or "").strip()
            raw_desc = str(node.get("description") or "").strip()
            if raw_desc:
                desc_text = BeautifulSoup(raw_desc, "lxml").get_text(separator=". ")
                desc_clean = re.sub(r"\s+", " ", desc_text).strip()
                sents = [
                    p.strip()
                    for p in re.split(r"(?<=[.!?])\s+", desc_clean)
                    if 25 <= len(p.strip()) <= 450
                ]
                if title:
                    sents.insert(0, f"Open role: {title}")
                job_postings.append({"title": title, "sentences": sents})

    for script in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        raw = script.string or script.get_text() or ""
        if not raw.strip():
            continue
        try:
            walk(json.loads(raw))
        except Exception:
            continue

    return {"organization": org_info, "people": people, "job_postings": job_postings}


def detect_ats_links(base_url: str, html: str) -> List[Tuple[str, str]]:
    """Detect publicly linked external ATS job boards (do NOT bypass auth/CAPTCHAs)."""
    soup = BeautifulSoup(html, "lxml")
    found: List[Tuple[str, str]] = []
    seen = set()
    for a in soup.find_all("a", href=True):
        full = urljoin(base_url, a["href"].strip()).split("#")[0]
        host = urlparse(full).netloc.lower()
        for ats_host in ATS_DOMAINS:
            if ats_host in host and full not in seen:
                seen.add(full)
                found.append((ats_host, full))
                break
        if len(found) >= 3:
            break
    return found


def detect_negative_evidence(sentences: List[str], source_url: str) -> List[Dict[str, Any]]:
    """Identify explicit public phrasing reducing RamAIn fit (already automated, competitor, API-first)."""
    findings: List[Dict[str, Any]] = []
    seen_categories: set[str] = set()
    for sentence in sentences:
        low = sentence.lower()
        for phrase, reason, category, penalty in NEGATIVE_EVIDENCE_RULES:
            if category in seen_categories:
                continue
            if phrase in low:
                seen_categories.add(category)
                findings.append(
                    {
                        "phrase": phrase,
                        "category": category,
                        "reason": reason,
                        "penalty": penalty,
                        "excerpt": sentence[:300],
                        "source_url": source_url,
                    }
                )
    return findings


def _needs_js_rendering(html: str, sentences: List[str]) -> bool:
    """Detect SPA shells or empty static HTML where Playwright rendering may uncover public text."""
    low = html.lower()
    spa_markers = ("__next_data__", 'id="root"', 'id="__next"', 'id="app"', "enable javascript")
    has_spa_shell = any(marker in low for marker in spa_markers)
    return len(sentences) < 3 or (has_spa_shell and len(sentences) < 6)


async def _render_with_playwright(
    url: str,
    timeout_ms: int = 12000,
    user_agent: str = "",
    executable_path: str = "",
    allow_localhost: bool = False,
) -> Optional[Tuple[str, str]]:
    """Optional Playwright JS-rendering fallback for permitted public pages."""
    validate_public_http_url(url, allow_localhost=allow_localhost)
    if "linkedin.com" in urlparse(url).netloc.lower():
        raise PermissionError("LinkedIn URLs are not permitted")
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        logger.warning("Playwright requested but package is not installed.")
        return None

    async with async_playwright() as p:
        launch_kwargs: Dict[str, Any] = {
            "headless": True,
            "args": ["--no-sandbox", "--disable-dev-shm-usage"],
        }
        if executable_path:
            launch_kwargs["executable_path"] = executable_path
        browser = await p.chromium.launch(**launch_kwargs)
        try:
            context = await browser.new_context(
                user_agent=user_agent or get_settings().research_user_agent,
                java_script_enabled=True,
            )
            page = await context.new_page()

            async def _route_filter(route):
                req_url = route.request.url
                if "linkedin.com" in urlparse(req_url).netloc.lower():
                    await route.abort()
                    return
                if route.request.resource_type in {"image", "media", "font"}:
                    await route.abort()
                    return
                await route.continue_()

            await page.route("**/*", _route_filter)
            await page.goto(url, wait_until="networkidle", timeout=timeout_ms)
            final_url = page.url
            validate_public_http_url(final_url, allow_localhost=allow_localhost)
            if "linkedin.com" in urlparse(final_url).netloc.lower():
                raise PermissionError("Redirect to LinkedIn is not permitted")
            rendered_html = await page.content()
            if len(rendered_html.encode("utf-8")) > MAX_RESPONSE_BYTES:
                rendered_html = rendered_html[:MAX_RESPONSE_BYTES]
            return final_url, rendered_html
        finally:
            await browser.close()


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
        if any(t in p_low for t in ("career", "job", "open-role", "join-us", "work-with-us", "claim", "underwrit", "operation", "policy-admin", "coi", "certificate", "submit")):
            seen.add(full)
            priority_buckets[0].append(full)
        elif any(t in p_low for t in ("tech", "integration", "billing", "finance", "accounts-payable", "compliance", "procurement", "faq", "help", "case")):
            seen.add(full)
            priority_buckets[1].append(full)
        elif any(t in p_low for t in ("service", "solution", "news", "press", "investor", "annual-report", "partner", "broker", "agent", "about")):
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
    """Extract explicitly published (name, title) pairs via JSON-LD, heading+sibling cards, and leaf blocks."""
    soup = BeautifulSoup(html, "lxml")
    results: List[Tuple[str, str]] = []
    seen = set()

    def _add(name_cand: str, title_cand: str) -> None:
        if len(results) >= 10:
            return
        clean_name = " ".join(name_cand.strip().split())
        if not _is_valid_person_name(clean_name):
            return
        key = (clean_name.lower(), title_cand.lower())
        if key not in seen:
            seen.add(key)
            results.append((clean_name, title_cand))

    # 1. JSON-LD Person schema (highest precision)
    for name, title in extract_jsonld_artifacts(html)["people"]:
        _add(name, title)

    # 2. Adjacent heading + title sibling cards (e.g., <h3>Jane Doe</h3><p>Chief Operating Officer</p>)
    for heading in soup.find_all(["h2", "h3", "h4", "strong"]):
        name_cand = re.sub(r"\s+", " ", heading.get_text(" ", strip=True))
        if not _is_valid_person_name(name_cand):
            continue
        sib = heading.find_next_sibling(["p", "span", "div", "em"])
        if sib is None:
            continue
        sib_text = re.sub(r"\s+", " ", sib.get_text(" ", strip=True))
        if len(sib_text) > 120:
            continue
        match = TITLE_PATTERN.search(sib_text)
        if match:
            _add(name_cand, match.group(0))

    # 3. Delimited leaf blocks (e.g., <div>Jane Doe | VP of Operations</div>)
    for block in soup.find_all(["div", "li", "article", "p"]):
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
        _add(segments[0], match.group(0))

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
        if NEGATION_PATTERNS.search(sentence) or MARKETING_NOISE_PATTERNS.search(sentence):
            continue
        low = sentence.lower()
        for rule in SIGNAL_RULES:
            if rule.category in used_categories_for_page:
                continue
            # Operational hiring phrases are meaningful ONLY on careers/jobs/docs/manual pages AND with real duty verb
            if rule.category == "operational_hiring" and (
                page_type not in {"careers", "docs", "manual"} or not DUTY_ACTION_VERBS.search(sentence)
            ):
                continue
            hit = next((kw for kw in rule.phrases if kw in low), None)
            if hit:
                if rule.category == "document_heavy_processes" and (sentence.strip().endswith("?") or len(sentence) < 55):
                    continue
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
    company.research_status = "in_progress"
    await db.flush()

    pages_crawled = 0
    evidence_created = 0
    signals_created = 0
    observed_excerpts: List[str] = []
    negative_evidence_found: List[Dict[str, Any]] = []
    seen_negative_cats: set[str] = set()
    all_platforms_found: List[Dict[str, str]] = []
    seen_platform_names: set[str] = set()
    detected_ats: List[Tuple[str, str]] = []
    crawled_page_types = set()
    visited_urls = set()
    missing_info: List[str] = []
    now = datetime.now(timezone.utc)

    async def _finalize_research(status_override: Optional[str] = None) -> ResearchJob:
        """Persist research profile (A-G), 25/25/20/15/15 score, conclusion, and lead rescore."""
        all_sources = (
            await db.execute(select(CompanySource).where(CompanySource.company_id == company.id, CompanySource.team_id == team_id))
        ).scalars().all()
        all_ev = (
            await db.execute(
                select(Evidence).where(Evidence.company_id == company.id, Evidence.team_id == team_id).order_by(Evidence.observed_at.desc())
            )
        ).scalars().all()
        all_sig = (
            await db.execute(
                select(OperationalSignal).where(OperationalSignal.company_id == company.id, OperationalSignal.team_id == team_id)
            )
        ).scalars().all()

        sc_cfg = (
            await db.execute(select(ScoringConfig).where(ScoringConfig.team_id == team_id))
        ).scalar_one_or_none()
        r_weights = sc_cfg.research_weights if (sc_cfg and sc_cfg.research_weights) else None

        score_res = compute_research_fit_score(
            evidence_rows=list(all_ev),
            signal_rows=list(all_sig),
            platforms_found=all_platforms_found,
            scale_indicator=company.scale_indicator,
            employee_count=company.employee_count,
            weights=r_weights,
        )
        profile, conclusion = build_research_profile_and_conclusion(
            company=company,
            sources=list(all_sources),
            evidence_rows=list(all_ev),
            signal_rows=list(all_sig),
            platforms_found=all_platforms_found,
            missing_info=missing_info,
            score_result=score_res,
        )

        # Attach multi-source web discovery metadata & cross-source verification
        if multi_source_summary is not None:
            profile["multi_source"] = multi_source_summary
        profile["cross_source_verification"] = verify_evidence_across_sources(
            list(all_ev),
            official_domain=company.domain if not (company.domain or "").startswith("unverified:") else None,
        )

        if not company.research_score_override:
            company.research_score = score_res["score"]
            company.research_fit_tier = score_res["fit_tier"]
        company.research_confidence = score_res["confidence"]
        company.research_score_breakdown = score_res["breakdown"]
        company.research_conclusion = conclusion
        company.research_profile_json = profile
        company.last_researched_at = datetime.now(timezone.utc)

        if status_override:
            company.research_status = status_override
        elif score_res["direct_count"] > 0 or score_res["indirect_count"] > 0:
            company.research_status = "completed"
        else:
            company.research_status = "insufficient_information"

        job.status = "completed"
        job.progress_pct = 100
        job.current_step = company.research_status.replace("_", " ").title()
        job.pages_crawled = pages_crawled
        job.evidence_found = evidence_created
        job.signals_found = signals_created
        job.missing_information = missing_info
        job.completed_at = datetime.now(timezone.utc)
        await db.flush()

        await recalculate_lead_score(db=db, team_id=team_id, company_id=company.id, actor_user_id=actor_user_id)
        return job

    async def _persist_finding_and_opportunity(item: Dict[str, Any], opp: Optional[Dict[str, Any]], fallback_method: str) -> None:
        nonlocal evidence_created, signals_created
        excerpt = str(item.get("excerpt") or "").strip()
        if not excerpt:
            return
        observed_excerpts.append(excerpt)
        content_hash = hashlib.sha256(f"{company.id}:{excerpt}".encode("utf-8")).hexdigest()
        ev = (
            await db.execute(select(Evidence).where(Evidence.company_id == company.id, Evidence.content_hash == content_hash))
        ).scalar_one_or_none()
        if ev is None:
            ev = Evidence(
                team_id=team_id,
                company_id=company.id,
                research_job_id=job.id,
                source_url=str(item["source_url"]),
                evidence_title=str(item.get("evidence_title") or "")[:300] or None,
                source_type=str(item.get("source_type") or "website"),
                publisher=str(item.get("publisher") or "")[:200] or None,
                published_at=str(item.get("published_at") or "")[:64] or None,
                page_title=str(item.get("page_title") or "")[:300] or None,
                page_type=str(item.get("page_type") or "general"),
                finding_category=str(item.get("finding_category") or "other"),
                confidence_level=str(item.get("confidence_level") or "medium"),
                evidence_level=str(item.get("evidence_level") or "INDIRECT"),
                workflow_name=str(item["workflow_name"])[:160] if item.get("workflow_name") else None,
                research_notes=str(item.get("research_notes") or "") or None,
                is_contradictory=bool(item.get("is_contradictory", False)),
                observed_fact=str(item.get("observed_fact") or excerpt[:200]),
                excerpt=excerpt,
                extraction_method=str(item.get("extraction_method") or fallback_method),
                verification_status="observed",
                content_hash=content_hash,
                observed_at=now,
            )
            db.add(ev)
            await db.flush()
            evidence_created += 1

        if opp is not None:
            sig_cat = str(opp["signal_category"])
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
                        workflow_name=str(opp.get("workflow_name") or "")[:160] or None,
                        process_summary=opp.get("process_summary"),
                        departments_roles=opp.get("departments_roles"),
                        employee_tasks=opp.get("employee_tasks"),
                        systems_involved=opp.get("systems_involved"),
                        manual_indicators=opp.get("manual_indicators"),
                        expected_benefit=opp.get("expected_benefit"),
                        feasibility=str(opp.get("feasibility") or "unknown"),
                        evidence_level="HYPOTHESIS",
                        possible_problem=str(opp["possible_problem"]),
                        ramain_use_case=str(opp["ramain_use_case"]),
                        confidence_level=str(opp.get("confidence_level") or "low"),
                        confidence_score=float(opp.get("confidence_score") or 0.55),
                        analysis_method="deterministic_pattern",
                        missing_information=str(opp.get("missing_information") or ""),
                        analyzed_at=now,
                    )
                )
                signals_created += 1

    job.progress_pct = 5
    job.current_step = "Checking identity & alternative public sources"
    await db.flush()

    multi_source_summary: Optional[Dict[str, Any]] = None
    try:
        # Multi-source web discovery (honestly reports when no search API key is configured)
        ms_res = await run_multi_source_discovery(
            company.name,
            industry=company.industry or company.insurance_category or "",
            location=company.location or "",
            official_domain=company.domain if not (company.domain or "").startswith("unverified:") else None,
            max_queries=settings.research_max_search_queries,
            results_per_query=settings.research_max_results_per_query,
        )
        for hit in ms_res.results:
            existing_ms = (
                await db.execute(
                    select(CompanySource.id).where(
                        CompanySource.company_id == company.id,
                        CompanySource.url == hit.url,
                    )
                )
            ).scalar_one_or_none()
            if existing_ms is None:
                db.add(
                    CompanySource(
                        team_id=team_id,
                        company_id=company.id,
                        source_type=f"web_{hit.category}",
                        url=hit.url,
                        title=(hit.title or hit.domain)[:300],
                        raw_meta={
                            "provider": hit.provider,
                            "category": hit.category,
                            "query": hit.query,
                            "snippet": hit.snippet[:400],
                            "published_at": hit.published_at,
                        },
                    )
                )
        for lim in ms_res.limitations:
            if lim not in missing_info:
                missing_info.append(lim)
        multi_source_summary = {
            "providers_used": ms_res.providers_used,
            "queries_run": [{"category": q.category, "query": q.query} for q in ms_res.queries_run],
            "sources_discovered": len(ms_res.results),
            "independent_domains": ms_res.independent_domains,
            "coverage": ms_res.coverage,
            "errors": ms_res.errors,
            "limitations": ms_res.limitations,
        }

        # Handle companies without verified websites (NEVER invent domains)
        if not company.website or not company.website.startswith(("http://", "https://")) or company.domain.startswith("unverified:"):
            wd = WikidataAdapter()
            resolved = await wd.resolve_official_website(company.name)
            if resolved:
                dup_dom = (
                    await db.execute(
                        select(Company.id).where(
                            Company.team_id == team_id,
                            Company.domain == resolved["domain"],
                            Company.id != company.id,
                        )
                    )
                ).scalar_one_or_none()
                if dup_dom is None:
                    company.website = resolved["website"]
                    company.domain = resolved["domain"]
                    company.domain_verification_status = (
                        "verified" if resolved.get("confidence") == "high" else "probable"
                    )
                    company.domain_source = "wikidata"
                if resolved.get("description") and not company.description:
                    company.description = resolved["description"]
                if resolved.get("employee_count") and not company.employee_count:
                    company.employee_count = resolved["employee_count"]
                existing_wd = (
                    await db.execute(
                        select(CompanySource.id).where(
                            CompanySource.company_id == company.id,
                            CompanySource.url == resolved["wikidata_url"],
                        )
                    )
                ).scalar_one_or_none()
                if existing_wd is None:
                    db.add(
                        CompanySource(
                            team_id=team_id,
                            company_id=company.id,
                            source_type="wikidata",
                            url=resolved["wikidata_url"],
                            title=f"Wikidata verified identity ({resolved['qid']})",
                        )
                    )

        # Public SEC EDGAR regulatory record check for CIK-tagged companies
        if company.external_id and company.external_id.startswith("CIK:"):
            cik_padded = company.external_id.split(":", 1)[1].zfill(10)
            sec_url = SUBMISSIONS_URL.format(cik_padded=cik_padded)
            try:
                async with httpx.AsyncClient(headers={"User-Agent": settings.sec_edgar_user_agent}, timeout=10.0) as sc:
                    s_resp = await sc.get(sec_url)
                    if s_resp.status_code == 200:
                        sub = s_resp.json()
                        sic_desc = sub.get("sicDescription") or ""
                        exchanges = ", ".join(sub.get("exchanges") or [])
                        tickers = ", ".join(sub.get("tickers") or [])
                        recent = (sub.get("filings") or {}).get("recent") or {}
                        forms = recent.get("form") or []
                        dates = recent.get("filingDate") or []
                        latest_10k = next((dates[i] for i, f in enumerate(forms) if f == "10-K" and i < len(dates)), None)
                        fact_text = (
                            f"SEC EDGAR filing record for {sub.get('name', company.name)} (CIK {cik_padded}"
                            + (f", SIC: {sic_desc}" if sic_desc else "")
                            + (f", Ticker: {tickers}" if tickers else "")
                            + (f", Exchange: {exchanges}" if exchanges else "")
                            + (f", Latest 10-K filed: {latest_10k}" if latest_10k else "")
                            + ")."
                        )
                        if not company.description:
                            company.description = fact_text
                        await _persist_finding_and_opportunity(
                            {
                                "evidence_title": "SEC EDGAR 10-K Regulatory Record",
                                "source_url": f"https://www.sec.gov/edgar/browse/?CIK={cik_padded}",
                                "source_type": "sec_filing",
                                "publisher": "U.S. SEC EDGAR",
                                "published_at": latest_10k,
                                "page_title": f"SEC Filings — {company.name}",
                                "page_type": "investors",
                                "finding_category": "other",
                                "confidence_level": "medium",
                                "evidence_level": "INDIRECT",
                                "observed_fact": fact_text,
                                "excerpt": fact_text,
                                "research_notes": "Official regulatory filing record; does not establish manual internal UI workflows by itself.",
                                "extraction_method": "sec_edgar_api",
                            },
                            None,
                            "sec_edgar_api",
                        )
            except Exception as exc:
                logger.warning(f"SEC EDGAR lookup skipped for {company.name}: {exc}")

        if not company.website or not company.website.startswith(("http://", "https://")) or company.domain.startswith("unverified:"):
            from app.integrations.wikidata.adapter import _build_search_variants

            attempted = ", ".join(f'"{v}"' for v in _build_search_variants(company.name))
            missing_info.append(
                f"No verified official website URL available after checking Wikidata variants ({attempted}) and regulatory records. "
                "Add or verify the official domain manually, or enable a permitted search/enrichment provider to resolve it automatically."
            )
            return await _finalize_research(status_override="needs_manual_verification")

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
            job.progress_pct = 10
            job.current_step = "Fetching homepage"
            await db.flush()

            home_resp = await _safe_get_html(client, company.website)
            if home_resp is None:
                raise ConnectionError(f"Unable to fetch valid HTML response from {company.website}")
            if home_resp.status_code in {401, 403}:
                raise PermissionError(f"Access restricted (HTTP {home_resp.status_code}) on {company.website}")

            home_html = home_resp.text
            home_url = str(home_resp.url)
            home_method = "http_bs4"
            if (
                settings.research_enable_playwright
                and home_resp.status_code < 400
                and "text/html" in home_resp.headers.get("content-type", "")
            ):
                _, tmp_sents = extract_clean_sentences(home_html)
                if _needs_js_rendering(home_html, tmp_sents):
                    rendered = await _render_with_playwright(
                        home_url,
                        timeout_ms=settings.research_request_timeout_seconds * 1000,
                        user_agent=settings.research_user_agent,
                        executable_path=settings.playwright_chromium_executable_path,
                    )
                    if rendered is not None:
                        home_url, home_html = rendered
                        home_method = "playwright_js"

            if home_resp.status_code < 400 and "text/html" in home_resp.headers.get("content-type", ""):
                discovered = discover_internal_links(
                    home_url,
                    home_html,
                    limit=max(0, settings.research_max_pages_per_company - 1),
                )
                urls_to_visit.extend(discovered)

            target_list = urls_to_visit[: settings.research_max_pages_per_company]
            total_targets = max(1, len(target_list))

            for idx, url in enumerate(target_list):
                await db.refresh(job, attribute_names=["cancelled_at"])
                if job.cancelled_at is not None:
                    job.status = "cancelled"
                    job.current_step = "Cancelled by user"
                    job.pages_crawled = pages_crawled
                    job.evidence_found = evidence_created
                    job.signals_found = signals_created
                    job.completed_at = datetime.now(timezone.utc)
                    company.research_status = "not_researched"
                    await db.flush()
                    return job

                norm_target = url.rstrip("/")
                if norm_target in visited_urls:
                    continue
                visited_urls.add(norm_target)

                job.progress_pct = min(85, 15 + int((idx / total_targets) * 70))
                job.current_step = f"Scanning page {idx + 1}/{total_targets}"
                await db.flush()

                page_method = "http_bs4"
                if idx == 0:
                    resp_url = home_url
                    html_body = home_html
                    page_method = home_method
                    if home_resp.status_code >= 400 or "text/html" not in home_resp.headers.get("content-type", ""):
                        continue
                else:
                    await asyncio.sleep(0.25)
                    if rp is not None and not rp.can_fetch(settings.research_user_agent, url):
                        continue
                    try:
                        resp = await _safe_get_html(client, url)
                    except (httpx.HTTPError, ValueError, PermissionError):
                        continue
                    if resp is None or resp.status_code >= 400 or "text/html" not in resp.headers.get("content-type", ""):
                        continue
                    resp_url = str(resp.url)
                    html_body = resp.text

                final_url = resp_url.rstrip("/")
                if idx > 0 and final_url != norm_target and final_url in visited_urls:
                    continue
                visited_urls.add(final_url)

                page_title, sentences = extract_clean_sentences(html_body)
                if idx > 0 and settings.research_enable_playwright and _needs_js_rendering(html_body, sentences):
                    try:
                        rendered = await _render_with_playwright(
                            resp_url,
                            timeout_ms=settings.research_request_timeout_seconds * 1000,
                            user_agent=settings.research_user_agent,
                            executable_path=settings.playwright_chromium_executable_path,
                        )
                        if rendered is not None:
                            resp_url, html_body = rendered
                            page_method = "playwright_js"
                            page_title, sentences = extract_clean_sentences(html_body)
                    except (PermissionError, ValueError, Exception) as exc:
                        logger.warning(f"Playwright fallback skipped for {resp_url}: {exc}")

                pages_crawled += 1
                page_type = classify_page_type(resp_url.rstrip("/"))
                crawled_page_types.add(page_type)

                jsonld = extract_jsonld_artifacts(html_body)
                org_meta = jsonld.get("organization") or {}
                if org_meta.get("description") and not company.description:
                    company.description = str(org_meta["description"])[:600]
                if org_meta.get("employee_count") and not company.employee_count:
                    company.employee_count = int(org_meta["employee_count"])
                if page_type == "homepage" and not company.description and sentences:
                    company.description = " ".join(sentences[:2])[:600]

                for ats_host, ats_url in detect_ats_links(resp_url, html_body):
                    if all(existing_url != ats_url for _, existing_url in detected_ats):
                        detected_ats.append((ats_host, ats_url))
                        existing_ats_src = (
                            await db.execute(
                                select(CompanySource.id).where(
                                    CompanySource.company_id == company.id,
                                    CompanySource.url == ats_url,
                                )
                            )
                        ).scalar_one_or_none()
                        if existing_ats_src is None:
                            db.add(
                                CompanySource(
                                    team_id=team_id,
                                    company_id=company.id,
                                    source_type="ats_job_board",
                                    url=ats_url,
                                    title=f"External ATS ({ats_host})",
                                )
                            )

                existing_src = (
                    await db.execute(
                        select(CompanySource.id).where(
                            CompanySource.company_id == company.id,
                            CompanySource.url == resp_url,
                        )
                    )
                ).scalar_one_or_none()
                if existing_src is None:
                    db.add(
                        CompanySource(
                            team_id=team_id,
                            company_id=company.id,
                            source_type=page_type,
                            url=resp_url,
                            title=(page_title or page_type.title())[:300],
                        )
                    )

                for neg in detect_negative_evidence(sentences, resp_url):
                    if neg["category"] not in seen_negative_cats:
                        seen_negative_cats.add(neg["category"])
                        negative_evidence_found.append(neg)

                # Step 2 Deep Workflow, Platform, Job Duty & Contradiction Analysis
                wf_findings, page_platforms, _contras = analyze_page_for_workflows_and_evidence(
                    sentences=sentences,
                    source_url=resp_url,
                    page_title=page_title or page_type.title(),
                    page_type=page_type,
                    source_type="website",
                    extraction_method=page_method,
                )
                for pl in page_platforms:
                    if pl["name"] not in seen_platform_names:
                        seen_platform_names.add(pl["name"])
                        all_platforms_found.append(pl)

                for f in wf_findings:
                    opp = build_workflow_opportunity(f)
                    await _persist_finding_and_opportunity(f, opp, page_method)

                # Structured JSON-LD JobPosting descriptions
                for jp in jsonld.get("job_postings") or []:
                    jp_findings, jp_platforms, _ = analyze_page_for_workflows_and_evidence(
                        sentences=jp["sentences"],
                        source_url=resp_url,
                        page_title=(jp.get("title") or page_title or "Job Posting")[:300],
                        page_type="careers",
                        source_type="job_posting",
                        extraction_method="jsonld_job_posting",
                    )
                    for pl in jp_platforms:
                        if pl["name"] not in seen_platform_names:
                            seen_platform_names.add(pl["name"])
                            all_platforms_found.append(pl)
                    for f in jp_findings:
                        opp = build_workflow_opportunity(f)
                        await _persist_finding_and_opportunity(f, opp, "jsonld_job_posting")

                # Backward-compatible signal categories for Lead scoring (deduplicated)
                legacy_matched = analyze_sentences_for_signals(sentences, resp_url, page_type)
                for m in legacy_matched:
                    ev_level = (
                        "DIRECT"
                        if (
                            page_type in {"careers", "docs"}
                            and m["signal_category"] in {"repetitive_manual_workflows", "multiple_systems_portals", "operational_hiring"}
                        )
                        else "INDIRECT"
                    )
                    finding_dict = {
                        "evidence_title": f"Signal: {str(m['signal_category']).replace('_', ' ').title()}",
                        "source_url": str(m["source_url"]),
                        "source_type": "website",
                        "publisher": urlparse(str(m["source_url"])).netloc.removeprefix("www."),
                        "page_title": (page_title or page_type.title())[:300],
                        "page_type": str(m["page_type"]),
                        "observed_fact": str(m["observed_fact"]),
                        "excerpt": str(m["excerpt"]),
                        "finding_category": (
                            "manual_work" if m["signal_category"] == "repetitive_manual_workflows"
                            else "multiple_systems" if m["signal_category"] == "multiple_systems_portals"
                            else "document_processing" if m["signal_category"] == "document_heavy_processes"
                            else "high_volume_processing" if m["signal_category"] == "high_volume_operations"
                            else str(m["signal_category"])
                        ),
                        "confidence_level": str(m["confidence_level"]),
                        "evidence_level": ev_level,
                        "research_notes": "Matched operational cue on public page; verify manual effort directly.",
                        "extraction_method": page_method,
                    }
                    opp_dict = {
                        "signal_category": str(m["signal_category"]),
                        "workflow_name": None,
                        "process_summary": None,
                        "departments_roles": None,
                        "employee_tasks": f"Observed excerpt: \"{str(m['excerpt'])[:220]}\"",
                        "systems_involved": None,
                        "manual_indicators": f"{ev_level} signal on {m['page_type']} page.",
                        "expected_benefit": "Potential reduction in repetitive computer-based tasks (verify volume first).",
                        "feasibility": "medium" if ev_level == "DIRECT" else "unknown",
                        "evidence_level": "HYPOTHESIS",
                        "possible_problem": str(m["possible_problem"]),
                        "ramain_use_case": str(m["ramain_use_case"]),
                        "confidence_level": str(m["confidence_level"]),
                        "confidence_score": float(m["confidence_score"]),
                        "missing_information": str(m["missing_information"]),
                    }
                    await _persist_finding_and_opportunity(finding_dict, opp_dict, page_method)

        job.progress_pct = 90
        job.current_step = "Building research profile & scoring"
        await db.flush()

        llm_items = await _optional_llm_synthesis(company.name, observed_excerpts)
        if llm_items:
            for item in llm_items:
                if not isinstance(item, dict) or not item.get("possible_problem"):
                    continue
                db.add(
                    OperationalSignal(
                        team_id=team_id,
                        company_id=company.id,
                        signal_category=str(item.get("signal_category", "repetitive_manual_workflows"))[:80],
                        evidence_level="HYPOTHESIS",
                        possible_problem=f"[AI Interpretation] {item['possible_problem']}",
                        ramain_use_case=str(item.get("ramain_use_case", "Evaluate RamAIn UI automation fit.")),
                        confidence_level="low",
                        confidence_score=0.55,
                        analysis_method="llm_assisted",
                        missing_information=str(item.get("missing_information", "Verify directly with operations leadership.")),
                        analyzed_at=now,
                    )
                )
                signals_created += 1

        if "careers" not in crawled_page_types:
            missing_info.append("No accessible public careers/jobs page found to assess operational duties.")
        if detected_ats:
            ats_hosts = ", ".join(sorted({h for h, _ in detected_ats}))
            missing_info.append(
                f"External ATS job board(s) linked ({ats_hosts}); inspect open operations/claims duties manually (not scraped)."
            )
        if pages_crawled == 0:
            missing_info.append("No HTML pages could be fetched (site may require JS rendering, block bots, or be offline).")
        if evidence_created == 0 and len(observed_excerpts) == 0:
            missing_info.append("Insufficient public evidence: no specific manual workflows, systems, or operational duties found on crawled pages.")

        lead_res = await db.execute(select(Lead).where(Lead.company_id == company.id, Lead.team_id == team_id))
        lead = lead_res.scalar_one_or_none()
        if lead is None:
            lead = Lead(team_id=team_id, company_id=company.id, pipeline_stage="discovered")
            db.add(lead)
            await db.flush()
        lead.negative_evidence = negative_evidence_found

        return await _finalize_research()

    except Exception as exc:
        company.research_status = "failed"
        job.status = "failed"
        job.current_step = "Failed"
        job.pages_crawled = pages_crawled
        job.error_message = f"{exc.__class__.__name__}: {exc}" if str(exc) else f"{exc.__class__.__name__}"
        job.completed_at = datetime.now(timezone.utc)
        await db.flush()
        return job
