"""Multi-source company research query generation, categorization, deduplication, and coverage."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set

from app.integrations.web_search.adapter import (
    BaseWebSearchProvider,
    SearchResult,
    canonicalize_url,
    extract_domain,
    get_configured_search_providers,
)

JOB_DOMAINS = (
    "greenhouse.io", "lever.co", "myworkdayjobs.com", "ashbyhq.com",
    "icims.com", "bamboohr.com", "smartrecruiters.com", "jobvite.com",
    "indeed.com", "ziprecruiter.com", "glassdoor.com",
)

REGULATORY_DOMAINS = (
    "sec.gov", "gov", "naic.org", "tdi.texas.gov", "insurance.ca.gov",
    "floir.com", "dfs.ny.gov",
)

NEWS_DOMAINS = (
    "businessinsurance.com", "insurancejournal.com", "reuters.com",
    "bloomberg.com", "prnewswire.com", "businesswire.com", "globenewswire.com",
    "apnews.com", "wsj.com", "cnbc.com", "forbes.com", "ambest.com",
)

DIRECTORY_DOMAINS = (
    "wikidata.org", "wikipedia.org", "crunchbase.com", "dnb.com",
    "zoominfo.com", "pitchbook.com", "bloomberg.com/profile",
)


@dataclass
class ResearchQuery:
    category: str
    query: str


@dataclass
class MultiSourceDiscoveryResult:
    queries_run: List[ResearchQuery] = field(default_factory=list)
    providers_used: List[str] = field(default_factory=list)
    results: List[SearchResult] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    coverage: Dict[str, Dict[str, int]] = field(default_factory=dict)
    independent_domains: int = 0


def generate_research_queries(
    company_name: str,
    industry: str = "",
    location: str = "",
    max_queries: int = 6,
) -> List[ResearchQuery]:
    """Generate industry-aware multi-category search queries for a company."""
    name = (company_name or "").strip()
    if not name:
        return []
    ind_low = (industry or "").lower()
    quoted = f'"{name}"'
    loc_hint = f" {location.split(',')[0].strip()}" if location and "," in location else ""

    queries: List[ResearchQuery] = [
        ResearchQuery(category="official_website", query=f"{quoted}{loc_hint} services operations"),
        ResearchQuery(category="job_posting", query=f"{quoted} careers operations jobs"),
        ResearchQuery(category="news", query=f"{quoted} news acquisition expansion technology"),
    ]

    if "insurance" in ind_low or any(k in ind_low for k in ("mga", "tpa", "carrier", "claims", "broker")):
        queries.extend(
            [
                ResearchQuery(category="job_posting", query=f"{quoted} claims underwriting policy administration jobs"),
                ResearchQuery(category="regulatory", query=f"{quoted} regulatory filing NAIC SEC insurance"),
                ResearchQuery(category="industry", query=f"{quoted} Insurance Journal OR Business Insurance"),
            ]
        )
    elif "financ" in ind_low or "mortgage" in ind_low or "loan" in ind_low:
        queries.extend(
            [
                ResearchQuery(category="job_posting", query=f"{quoted} loan processing servicing operations jobs"),
                ResearchQuery(category="regulatory", query=f"{quoted} SEC filing regulatory disclosure"),
            ]
        )
    elif "pharma" in ind_low or "health" in ind_low:
        queries.extend(
            [
                ResearchQuery(category="job_posting", query=f"{quoted} revenue cycle operations administration jobs"),
                ResearchQuery(category="regulatory", query=f"{quoted} FDA OR SEC filing compliance"),
            ]
        )
    else:
        queries.extend(
            [
                ResearchQuery(category="job_posting", query=f"{quoted} accounts payable administrative data entry jobs"),
                ResearchQuery(category="regulatory", query=f"{quoted} SEC filing public disclosures"),
            ]
        )

    return queries[: max(1, max_queries)]


def categorize_source_url(url: str, official_domain: Optional[str] = None) -> str:
    """Categorize a discovered URL into a structured research source category."""
    canon = canonicalize_url(url)
    host = extract_domain(canon)
    path_low = canon.lower()
    clean_official = (official_domain or "").lower().removeprefix("www.")

    if clean_official and not clean_official.startswith("unverified:") and (
        host == clean_official or host.endswith(f".{clean_official}")
    ):
        if any(k in path_low for k in ("/career", "/jobs", "/join")):
            return "job_posting"
        return "official_website"
    if any(host == d or host.endswith(f".{d}") for d in JOB_DOMAINS):
        return "job_posting"
    if any(host == d or host.endswith(f".{d}") for d in REGULATORY_DOMAINS):
        return "regulatory"
    if any(host == d or host.endswith(f".{d}") for d in NEWS_DOMAINS):
        return "news"
    if any(d in host for d in DIRECTORY_DOMAINS):
        return "directory"
    return "industry" if any(k in path_low for k in ("report", "whitepaper", "case-study", "insights")) else "other"


def compute_source_coverage(results: Sequence[SearchResult]) -> tuple[Dict[str, Dict[str, int]], int]:
    """Compute per-category result counts and total unique independent domains."""
    coverage: Dict[str, Dict[str, int]] = {}
    all_domains: Set[str] = set()
    by_cat_domains: Dict[str, Set[str]] = {}

    for r in results:
        cat = r.category or "other"
        coverage.setdefault(cat, {"sources_found": 0, "unique_domains": 0})
        coverage[cat]["sources_found"] += 1
        by_cat_domains.setdefault(cat, set()).add(r.domain)
        if r.domain:
            all_domains.add(r.domain)

    for cat, doms in by_cat_domains.items():
        coverage[cat]["unique_domains"] = len(doms)

    return coverage, len(all_domains)


async def run_multi_source_discovery(
    company_name: str,
    *,
    industry: str = "",
    location: str = "",
    official_domain: Optional[str] = None,
    providers: Optional[Sequence[BaseWebSearchProvider]] = None,
    max_queries: int = 6,
    results_per_query: int = 5,
) -> MultiSourceDiscoveryResult:
    """Execute industry-aware queries across configured search providers with error isolation."""
    out = MultiSourceDiscoveryResult()
    active_providers = list(providers) if providers is not None else get_configured_search_providers()
    queries = generate_research_queries(company_name, industry=industry, location=location, max_queries=max_queries)
    out.queries_run = queries

    if not active_providers:
        out.limitations.append(
            "No external web search provider is configured (set BRAVE_SEARCH_API_KEY or GOOGLE_CSE_API_KEY + GOOGLE_CSE_CX). "
            "Research relies on official website, Wikidata, and SEC EDGAR sources only."
        )
        return out

    seen_urls: Set[str] = set()
    for provider in active_providers:
        out.providers_used.append(provider.provider_name)
        for rq in queries:
            try:
                hits = await provider.search(rq.query, count=results_per_query)
            except Exception as exc:
                out.errors.append(f"{provider.provider_name} query failed ({rq.category}): {exc}")
                continue
            for hit in hits:
                canon = canonicalize_url(hit.url)
                if not canon or canon in seen_urls:
                    continue
                seen_urls.add(canon)
                hit.url = canon
                hit.domain = extract_domain(canon)
                hit.category = categorize_source_url(canon, official_domain=official_domain)
                out.results.append(hit)

    out.coverage, out.independent_domains = compute_source_coverage(out.results)
    if not out.results and not out.errors:
        out.limitations.append("Search queries executed cleanly but returned no relevant public results.")
    return out


def verify_evidence_across_sources(
    evidence_rows: Sequence[object],
    *,
    official_domain: Optional[str] = None,
) -> Dict[str, object]:
    """Verify evidence claims across genuinely independent publisher domains.

    Classifications:
    - DIRECT: explicitly supported by a primary/direct company source.
    - CORROBORATED: supported by 2+ unique independent domains (not syndicated copies).
    - CONFLICTED: at least one contradictory evidence item exists for the same category.
    - INDIRECT: contextual or secondary evidence only.
    - UNVERIFIED: no supporting evidence found.
    """
    clean_official = (official_domain or "").lower().removeprefix("www.")
    by_category: Dict[str, List[object]] = {}
    seen_hashes: Set[str] = set()
    syndicated_duplicates = 0

    for ev in evidence_rows:
        ch = getattr(ev, "content_hash", "") or ""
        if ch and ch in seen_hashes:
            syndicated_duplicates += 1
            continue
        if ch:
            seen_hashes.add(ch)
        cat = str(getattr(ev, "finding_category", "other") or "other")
        by_category.setdefault(cat, []).append(ev)

    findings: List[Dict[str, object]] = []
    corroborated_count = 0
    conflicted_count = 0

    for cat, items in sorted(by_category.items()):
        domains: Set[str] = set()
        urls: List[str] = []
        has_direct = False
        has_contra = False
        for ev in items:
            url = str(getattr(ev, "source_url", "") or "")
            dom = extract_domain(url)
            if dom:
                domains.add(dom)
            if url and url not in urls:
                urls.append(url)
            if str(getattr(ev, "evidence_level", "")).upper() == "DIRECT":
                has_direct = True
            if bool(getattr(ev, "is_contradictory", False)):
                has_contra = True

        # Only distinct non-empty domains count as independent publishers
        independent_count = len(domains)
        if has_contra:
            status = "CONFLICTED"
            conflicted_count += 1
            explanation = f"Conflicting evidence detected across {independent_count} domain(s) for '{cat}'."
        elif independent_count >= 2:
            status = "CORROBORATED"
            corroborated_count += 1
            explanation = f"Supported by {independent_count} independent domains ({', '.join(sorted(domains))})."
        elif has_direct:
            status = "DIRECT"
            explanation = "Explicitly supported by a direct source; awaiting independent external corroboration."
        elif items:
            status = "INDIRECT"
            explanation = "Supported by contextual/secondary evidence from a single domain."
        else:
            status = "UNVERIFIED"
            explanation = "No supporting evidence collected."

        has_external = any(
            d != clean_official and not d.endswith(f".{clean_official}")
            for d in domains
            if clean_official and not clean_official.startswith("unverified:")
        )
        findings.append(
            {
                "category": cat,
                "classification": status,
                "evidence_count": len(items),
                "independent_domains": sorted(domains),
                "independent_domain_count": independent_count,
                "includes_external_source": has_external,
                "source_urls": urls[:6],
                "explanation": explanation,
            }
        )

    return {
        "total_categories": len(findings),
        "corroborated_categories": corroborated_count,
        "conflicted_categories": conflicted_count,
        "syndicated_duplicates_excluded": syndicated_duplicates,
        "findings": findings,
    }
