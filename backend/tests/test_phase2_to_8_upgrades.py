"""Tests for Phase 2–8 upgrades: SEC EDGAR, Apollo rate-limits/reveal, JSON-LD, Playwright JS fallback,
leadership rationale, negative evidence scoring, integration statuses, and durable job queue.
"""

import os
import threading
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest
import respx
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.integrations.apollo.adapter import APOLLO_BASE_URL, ApolloAdapter
from app.integrations.sec_edgar.adapter import EFTS_SEARCH_URL, SUBMISSIONS_URL
from app.models.company import Company, ResearchJob
from app.models.crm import Contact, Lead
from app.models.system import Integration
from app.services.contacts import compute_relevance_rationale
from app.services.job_worker import enqueue_research_job, is_retryable_error
from app.services.research import (
    _needs_js_rendering,
    _render_with_playwright,
    analyze_sentences_for_signals,
    detect_ats_links,
    detect_negative_evidence,
    extract_clean_sentences,
    extract_jsonld_artifacts,
    extract_public_leadership_contacts,
)
from app.services.scoring import recalculate_lead_score

CACHED_CHROMIUM_SHELL = (
    "/Users/prempalhade/Library/Caches/ms-playwright/chromium_headless_shell-1254/"
    "chrome-headless-shell-mac-arm64/chrome-headless-shell"
)


async def _register_and_auth(client: AsyncClient, email: str, team: str = "Upgrade Test Team") -> tuple[dict, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": "Test Operator", "team_name": team},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]["team_id"]


@pytest.mark.asyncio
@respx.mock
async def test_sec_edgar_discovery_no_fabricated_domains_and_bulk_import(client: AsyncClient):
    headers, _ = await _register_and_auth(client, "sec@ramain-test.io")

    respx.get(EFTS_SEARCH_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "hits": {
                    "total": {"value": 2},
                    "hits": [
                        {
                            "_source": {
                                "ciks": ["0000315293"],
                                "sics": ["6411"],
                                "display_names": ["AON CORP  (AON)  (CIK 0000315293)"],
                                "biz_locations": ["Chicago, IL"],
                                "file_date": "2025-02-20",
                                "adsh": "0000315293-25-000010",
                            }
                        },
                        # Duplicate CIK should be deduplicated
                        {
                            "_source": {
                                "ciks": ["0000315293"],
                                "sics": ["6411"],
                                "display_names": ["AON CORP  (AON)  (CIK 0000315293)"],
                                "biz_locations": ["Chicago, IL"],
                                "file_date": "2024-02-20",
                                "adsh": "0000315293-24-000010",
                            }
                        },
                        {
                            "_source": {
                                "ciks": ["0000354190"],
                                "sics": ["6411"],
                                "display_names": ["GALLAGHER ARTHUR J & CO  (AJG)  (CIK 0000354190)"],
                                "biz_locations": ["Itasca, IL"],
                                "file_date": "2025-02-18",
                                "adsh": "0000354190-25-000012",
                            }
                        },
                    ],
                }
            },
        )
    )
    respx.get(SUBMISSIONS_URL.format(cik_padded="0000315293")).mock(
        return_value=httpx.Response(200, json={"name": "AON CORP", "website": "", "sicDescription": "Insurance Agents & Brokers", "tickers": ["AON"]})
    )
    respx.get(SUBMISSIONS_URL.format(cik_padded="0000354190")).mock(
        return_value=httpx.Response(200, json={"name": "ARTHUR J. GALLAGHER & CO.", "website": "https://www.ajg.com", "sicDescription": "Insurance Agents & Brokers", "tickers": ["AJG"]})
    )

    resp = await client.post(
        "/api/v1/discovery/search",
        headers=headers,
        json={"source": "sec_edgar", "industry": "Insurance", "country": "United States", "per_page": 10},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["results"]) == 2
    aon = body["results"][0]
    ajg = body["results"][1]
    assert aon["website"] is None and aon["needs_website"] is True  # NEVER fabricates domain!
    assert ajg["domain"] == "ajg.com"

    bulk = await client.post(
        "/api/v1/companies/bulk-import",
        headers=headers,
        json={
            "items": [
                {"name": ajg["name"], "website": ajg["website"], "industry": "Insurance", "discovery_source": "sec_edgar"},
                {"name": "Duplicate AJG", "website": "https://ajg.com", "industry": "Insurance", "discovery_source": "sec_edgar"},
            ],
            "trigger_research": False,
        },
    )
    assert bulk.status_code == 200, bulk.text
    assert bulk.json()["imported_count"] == 1
    assert bulk.json()["duplicate_count"] == 1


@pytest.mark.asyncio
@respx.mock
async def test_apollo_filters_rate_limits_and_reveal_credit_guard(
    client: AsyncClient, db_session: AsyncSession, monkeypatch
):
    monkeypatch.setenv("APOLLO_API_KEY", "test-apollo-key")
    get_settings.cache_clear()
    try:
        headers, _ = await _register_and_auth(client, "apollo@ramain-test.io")

        # Initial status from env MUST be 'configured', NEVER 'connected'
        ints = (await client.get("/api/v1/integrations", headers=headers)).json()
        apollo_int = next(i for i in ints if i["provider"] == "apollo")
        assert apollo_int["status"] == "configured"

        # Rate-limit headers & filters in search_companies
        route = respx.post(f"{APOLLO_BASE_URL}/mixed_companies/search").mock(
            return_value=httpx.Response(
                200,
                headers={"x-rate-limit-limit": "100", "x-rate-limit-remaining": "97"},
                json={"organizations": [{"id": "org1", "name": "Apex MGA", "primary_domain": "apexmga.example", "estimated_num_employees": 250}], "pagination": {"page": 1, "per_page": 15, "total_entries": 1, "total_pages": 1}},
            )
        )
        adapter = ApolloAdapter()
        s_res = await adapter.search_companies(
            {"industry": "Insurance", "business_categories": ["MGA"], "domain": "https://www.apexmga.example/about", "employee_range": "201,500"}
        )
        assert s_res.ok is True
        assert s_res.details["rate_limits"]["x-rate-limit-remaining"] == "97"
        assert route.called

        # 403 marks blocked
        respx.post(f"{APOLLO_BASE_URL}/mixed_companies/search").mock(return_value=httpx.Response(403, json={"error": "plan"}))
        search_resp = await client.post(
            "/api/v1/discovery/search",
            headers=headers,
            json={"source": "apollo", "industry": "Insurance", "country": "United States"},
        )
        assert search_resp.status_code == 400
        ints_after = (await client.get("/api/v1/integrations", headers=headers)).json()
        assert next(i for i in ints_after if i["provider"] == "apollo")["status"] == "blocked"

        # Create company & Apollo contact to test reveal credit guard
        comp_resp = await client.post(
            "/api/v1/companies",
            headers=headers,
            json={"name": "Apex MGA", "website": "https://apexmga.example", "industry": "Insurance"},
        )
        assert comp_resp.status_code == 201
        cid = comp_resp.json()["id"]
        c_obj = Contact(
            team_id=uuid.UUID(comp_resp.json()["lead_id"]) and (await db_session.execute(select(Company).where(Company.id == uuid.UUID(cid)))).scalar_one().team_id,
            company_id=uuid.UUID(cid),
            full_name="Dana K***",
            job_title="VP of Operations",
            data_source="apollo",
            verification_status="unverified",
            apollo_person_id="apollo_p_123",
            collected_at=datetime.now(timezone.utc),
        )
        db_session.add(c_obj)
        await db_session.commit()

        # Without confirm_credit_spend=true -> HTTP 400
        deny = await client.post(
            "/api/v1/integrations/apollo/reveal-contacts",
            headers=headers,
            json={"contact_ids": [str(c_obj.id)], "confirm_credit_spend": False},
        )
        assert deny.status_code == 400

        # With confirmation -> calls bulk_match and unlocks real email (ignores placeholder)
        respx.post(f"{APOLLO_BASE_URL}/people/bulk_match").mock(
            return_value=httpx.Response(
                200,
                json={"matches": [{"id": "apollo_p_123", "name": "Dana Keller", "title": "VP of Operations", "email": "dana@apexmga.example"}]},
            )
        )
        ok_rev = await client.post(
            "/api/v1/integrations/apollo/reveal-contacts",
            headers=headers,
            json={"contact_ids": [str(c_obj.id)], "confirm_credit_spend": True},
        )
        assert ok_rev.status_code == 200, ok_rev.text
        assert ok_rev.json()["revealed_count"] == 1
        assert ok_rev.json()["credits_consumed"] == 1
    finally:
        get_settings.cache_clear()


def test_jsonld_heading_leadership_ats_and_negative_evidence():
    html = """
    <html><head><title>Midwest TPA</title>
    <script type="application/ld+json">
    {
      "@graph": [
        {"@type": "Organization", "name": "Midwest TPA", "description": "Regional insurance TPA.", "numberOfEmployees": {"value": 420}},
        {"@type": "Person", "name": "Elena Rostova", "jobTitle": "Chief Operating Officer"},
        {"@type": "JobPosting", "title": "Claims Processor", "description": "<p>Keying data across multiple carrier portals and processing ACORD forms daily.</p>"}
      ]
    }
    </script></head><body>
    <a href="https://boards.greenhouse.io/midwesttpa">Open Jobs</a>
    <div><h3>Marcus Vance</h3><p>Head of Claims Operations</p></div>
    <div><h3>Our Mission</h3><p>Head of Operations Excellence</p></div>
    <p>Privacy policy and cookie policy. All rights reserved.</p>
    </body></html>
    """
    jsonld = extract_jsonld_artifacts(html)
    assert jsonld["organization"]["employee_count"] == 420
    assert ("Elena Rostova", "Chief Operating Officer") in jsonld["people"]
    assert len(jsonld["job_postings"]) == 1

    people = extract_public_leadership_contacts(html)
    assert ("Elena Rostova", "Chief Operating Officer") in people
    assert ("Marcus Vance", "Head of Claims") in people or any(n == "Marcus Vance" for n, _ in people)
    assert not any(n == "Our Mission" for n, _ in people)

    ats = detect_ats_links("https://midwesttpa.example", html)
    assert ats and ats[0][0] == "greenhouse.io"

    _, sents = extract_clean_sentences(html)
    assert analyze_sentences_for_signals(sents, "https://midwesttpa.example", "homepage") == []

    neg = detect_negative_evidence(
        ["We build autonomous AI employees for enterprise teams."],
        "https://competitor.example",
    )
    assert neg and neg[0]["category"] == "competitor_or_vendor"

    rationale, wf = compute_relevance_rationale("Chief Executive Officer", industry="Insurance", signals=[])
    assert "not always the day-to-day workflow owner" in rationale
    assert wf == "Executive sponsorship"


@pytest.mark.asyncio
async def test_scoring_negative_evidence_and_no_evidence_cap(db_session: AsyncSession, client: AsyncClient):
    headers, team_id_str = await _register_and_auth(client, "score@ramain-test.io")
    team_id = uuid.UUID(team_id_str)

    comp = Company(
        team_id=team_id,
        name="NoEvidence Broker",
        website="https://noev.example",
        domain="noev.example",
        industry="Insurance",
        research_status="completed",
        discovered_at=datetime.now(timezone.utc),
    )
    db_session.add(comp)
    await db_session.flush()
    db_session.add(
        Contact(
            team_id=team_id,
            company_id=comp.id,
            full_name="Pat Mercer",
            job_title="Chief Operating Officer",
            verification_status="source_verified",
            data_source="company_website",
            collected_at=datetime.now(timezone.utc),
        )
    )
    lead = Lead(team_id=team_id, company_id=comp.id, pipeline_stage="research_completed")
    db_session.add(lead)
    await db_session.flush()

    rescored = await recalculate_lead_score(db=db_session, team_id=team_id, company_id=comp.id)
    assert rescored.current_score < 50
    assert rescored.priority == "low"

    # Competitor negative evidence forces 'unqualified'
    rescored.negative_evidence = [
        {"category": "competitor_or_vendor", "reason": "Direct competitor", "penalty": 35}
    ]
    rescored2 = await recalculate_lead_score(db=db_session, team_id=team_id, company_id=comp.id)
    assert rescored2.priority == "unqualified"
    assert rescored2.current_score == 0
    assert rescored2.score_breakdown["negative_evidence"]["penalty"] == -35


@pytest.mark.asyncio
async def test_durable_job_dedup_cancel_retry_and_retryable_classifier(client: AsyncClient, db_session: AsyncSession):
    headers, team_id_str = await _register_and_auth(client, "jobs@ramain-test.io")
    comp_resp = await client.post(
        "/api/v1/companies",
        headers=headers,
        json={"name": "Durable Corp", "website": "https://durable.example", "industry": "Insurance"},
    )
    cid = comp_resp.json()["id"]

    j1 = await client.post(f"/api/v1/research/companies/{cid}/run", headers=headers)
    j2 = await client.post(f"/api/v1/research/companies/{cid}/run", headers=headers)
    assert j1.status_code == 200 and j2.status_code == 200
    assert j1.json()["id"] == j2.json()["id"]  # Deduplicated active queued job!

    jid = j1.json()["id"]
    cancelled = await client.post(f"/api/v1/research/jobs/{jid}/cancel", headers=headers)
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"

    retried = await client.post(f"/api/v1/research/jobs/{jid}/retry", headers=headers)
    assert retried.status_code == 200 and retried.json()["status"] == "queued"

    assert is_retryable_error("robots.txt disallows crawling") is False
    assert is_retryable_error("Access restricted (HTTP 403)") is False
    assert is_retryable_error("Connection timed out") is True


@pytest.mark.asyncio
async def test_playwright_js_fallback_live_local_server():
    if not os.path.exists(CACHED_CHROMIUM_SHELL):
        pytest.skip("Playwright Chromium headless shell not cached in this environment")

    js_html = (
        "<html><head><title>SPA Carrier</title></head><body>"
        '<div id="root">Please enable JavaScript</div>'
        "<script>"
        "document.getElementById('root').innerHTML = "
        "'<p>Our operations team manually processes thousands of claims across multiple legacy carrier portals every week.</p>';"
        "</script></body></html>"
    )

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(js_html.encode("utf-8"))

        def log_message(self, *_args):
            return

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # Static HTML fails detection -> triggers JS fallback
        _, static_sents = extract_clean_sentences(js_html)
        assert _needs_js_rendering(js_html, static_sents) is True

        rendered = await _render_with_playwright(
            f"http://127.0.0.1:{port}/",
            timeout_ms=10000,
            executable_path=CACHED_CHROMIUM_SHELL,
            allow_localhost=True,
        )
        assert rendered is not None
        _final_url, rendered_html = rendered
        _, rendered_sents = extract_clean_sentences(rendered_html)
        assert any("legacy carrier portals" in s.lower() for s in rendered_sents)
    finally:
        server.shutdown()
        server.server_close()
