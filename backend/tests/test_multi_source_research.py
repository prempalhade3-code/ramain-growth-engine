"""Unit and integration tests for pluggable multi-source web search and research discovery."""

import pytest
import respx
import httpx

from app.integrations.web_search.adapter import (
    BRAVE_SEARCH_URL,
    BaseWebSearchProvider,
    BraveSearchProvider,
    SearchResult,
    canonicalize_url,
)
from app.services.multi_source_research import (
    categorize_source_url,
    compute_source_coverage,
    generate_research_queries,
    run_multi_source_discovery,
    verify_evidence_across_sources,
)


def test_canonicalize_url_strips_tracking_and_www():
    u1 = canonicalize_url("https://www.ajg.com/services/?utm_source=test&b=2&a=1#top")
    u2 = canonicalize_url("https://ajg.com/services?a=1&b=2")
    assert u1 == u2 == "https://ajg.com/services?a=1&b=2"


def test_generate_research_queries_is_industry_aware():
    ins_queries = generate_research_queries("Higginbotham", industry="Insurance", location="Fort Worth, TX")
    ins_text = " ".join(q.query.lower() for q in ins_queries)
    assert "claims" in ins_text
    assert "naic" in ins_text

    pharma_queries = generate_research_queries("Acme Bio", industry="Pharma & Healthcare", location="Boston, MA")
    pharma_text = " ".join(q.query.lower() for q in pharma_queries)
    assert "revenue cycle" in pharma_text
    assert "claims" not in pharma_text


def test_categorize_source_url_and_independent_domains():
    assert categorize_source_url("https://www.ajg.com/careers/claims-specialist", official_domain="ajg.com") == "job_posting"
    assert categorize_source_url("https://www.ajg.com/about", official_domain="ajg.com") == "official_website"
    assert categorize_source_url("https://boards.greenhouse.io/ajg/jobs/123") == "job_posting"
    assert categorize_source_url("https://www.sec.gov/edgar/browse/?CIK=000001") == "regulatory"
    assert categorize_source_url("https://www.insurancejournal.com/news/2026/01/test") == "news"
    assert categorize_source_url("https://www.wikidata.org/wiki/Q4799191") == "directory"

    results = [
        SearchResult(query="q", title="t1", url="https://prnewswire.com/a", snippet="", domain="prnewswire.com", provider="mock", category="news"),
        SearchResult(query="q", title="t2", url="https://prnewswire.com/b", snippet="", domain="prnewswire.com", provider="mock", category="news"),
        SearchResult(query="q", title="t3", url="https://sec.gov/c", snippet="", domain="sec.gov", provider="mock", category="regulatory"),
    ]
    cov, indep = compute_source_coverage(results)
    assert cov["news"]["sources_found"] == 2
    assert cov["news"]["unique_domains"] == 1
    assert indep == 2


@pytest.mark.asyncio
@respx.mock
async def test_brave_provider_normalizes_and_deduplicates():
    respx.get(BRAVE_SEARCH_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "web": {
                    "results": [
                        {
                            "title": "AJG Claims",
                            "url": "https://www.ajg.com/claims/?utm_source=brave",
                            "description": "Claims administration services.",
                            "page_age": "2026-01-10",
                        },
                        {
                            "title": "AJG Claims Duplicate",
                            "url": "https://ajg.com/claims/",
                            "description": "Duplicate URL.",
                        },
                    ]
                }
            },
        )
    )
    provider = BraveSearchProvider("test-key-not-real")
    res = await run_multi_source_discovery(
        "Arthur J. Gallagher",
        industry="Insurance",
        official_domain="ajg.com",
        providers=[provider],
        max_queries=1,
    )
    assert len(res.results) == 1
    assert res.results[0].url == "https://ajg.com/claims"
    assert res.results[0].category == "official_website"
    assert res.providers_used == ["brave_search"]


class _FailingProvider(BaseWebSearchProvider):
    provider_name = "failing_mock"

    @property
    def is_configured(self) -> bool:
        return True

    async def search(self, query: str, *, count: int = 5, timeout: float = 10.0):
        raise RuntimeError("Simulated provider outage")


@pytest.mark.asyncio
async def test_provider_failure_is_isolated_and_unconfigured_is_honest():
    unconf = await run_multi_source_discovery("TestCo", industry="Insurance", providers=[])
    assert unconf.results == []
    assert any("No external web search provider is configured" in msg for msg in unconf.limitations)

    failed = await run_multi_source_discovery("TestCo", industry="Insurance", providers=[_FailingProvider()], max_queries=2)
    assert failed.results == []
    assert len(failed.errors) == 2


def test_cross_source_verification_corroboration_syndication_and_conflicts():
    from types import SimpleNamespace

    ev_rows = [
        SimpleNamespace(
            finding_category="claims_processing",
            evidence_level="DIRECT",
            source_url="https://ajg.com/claims",
            content_hash="hash_a",
            is_contradictory=False,
        ),
        # Syndicated duplicate (same content_hash, different URL) must be excluded
        SimpleNamespace(
            finding_category="claims_processing",
            evidence_level="INDIRECT",
            source_url="https://syndicate.example.com/copy",
            content_hash="hash_a",
            is_contradictory=False,
        ),
        # Genuine second independent source
        SimpleNamespace(
            finding_category="claims_processing",
            evidence_level="INDIRECT",
            source_url="https://businessinsurance.com/ajg-claims",
            content_hash="hash_b",
            is_contradictory=False,
        ),
        # Conflicting claim category
        SimpleNamespace(
            finding_category="manual_work",
            evidence_level="INDIRECT",
            source_url="https://ajg.com/automation",
            content_hash="hash_c",
            is_contradictory=True,
        ),
    ]
    res = verify_evidence_across_sources(ev_rows, official_domain="ajg.com")
    assert res["syndicated_duplicates_excluded"] == 1
    assert res["corroborated_categories"] == 1
    assert res["conflicted_categories"] == 1

    by_cat = {f["category"]: f for f in res["findings"]}
    assert by_cat["claims_processing"]["classification"] == "CORROBORATED"
    assert by_cat["claims_processing"]["independent_domain_count"] == 2
    assert by_cat["claims_processing"]["includes_external_source"] is True
    assert by_cat["manual_work"]["classification"] == "CONFLICTED"
