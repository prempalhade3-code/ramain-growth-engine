"""Automated tests for Step 2 Deep Company Research, Workflows, Epistemic Evidence & 25/25/20/15/15 Scoring."""

import httpx
import pytest
import respx
from httpx import AsyncClient

from app.integrations.sec_edgar.adapter import SUBMISSIONS_URL
from app.integrations.wikidata.adapter import WIKIDATA_API_URL
from app.services.research_intelligence import (
    analyze_page_for_workflows_and_evidence,
    build_workflow_opportunity,
    compute_research_fit_score,
    extract_platforms_from_text,
)


async def _auth(client: AsyncClient, email: str = "step2@ramain-test.io") -> dict:
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": "Research Lead", "team_name": "Step2 Team"},
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_workflow_platform_job_duty_and_contradiction_detection():
    # Platforms detected ONLY when literally cited
    assert extract_platforms_from_text("We handle commercial insurance policies.") == []
    pls = extract_platforms_from_text("Claims teams work in Guidewire ClaimCenter and Applied Epic alongside ACORD forms.")
    names = {p["name"] for p in pls}
    assert {"Guidewire ClaimCenter", "Applied Epic", "ACORD"}.issubset(names)

    # Bare job title without duty verb MUST NOT fire operational_hiring
    bare, _, _ = analyze_page_for_workflows_and_evidence(
        sentences=["Our experienced claims specialists care deeply about every customer."],
        source_url="https://carrier.example/careers",
        page_title="Careers",
        page_type="careers",
    )
    assert not any(f["finding_category"] == "operational_hiring" for f in bare)

    # Real job duty with action verb + workflow + platform -> DIRECT evidence + HYPOTHESIS opportunity
    rich, found_pls, contras = analyze_page_for_workflows_and_evidence(
        sentences=[
            "The Claims Processor verifies incoming ACORD forms and enters first notice of loss details into Guidewire ClaimCenter across multiple carrier portals.",
            "Staff reconcile monthly premium bordereaux spreadsheets and process supplier invoice payments.",
        ],
        source_url="https://mga.example/careers/claims-processor",
        page_title="Claims Processor Job",
        page_type="careers",
        source_type="job_posting",
    )
    assert len(rich) >= 2
    assert any(f["evidence_level"] == "DIRECT" for f in rich)
    assert any(f.get("workflow_name") == "First Notice of Loss (FNOL)" for f in rich)
    assert any(f.get("workflow_name") == "Underwriting Submission Processing" or f.get("workflow_name") == "Premium & Agency Bill Reconciliation" for f in rich)
    assert any(p["name"] == "Guidewire ClaimCenter" for p in found_pls)
    opp = build_workflow_opportunity(next(f for f in rich if f.get("workflow_key")))
    assert opp is not None and opp["evidence_level"] == "HYPOTHESIS"
    assert not contras

    # Contradictory evidence detected
    _, _, contras2 = analyze_page_for_workflows_and_evidence(
        sentences=["Our platform achieves 100% straight-through processing with zero manual review."],
        source_url="https://vendor.example/",
        page_title="Home",
        page_type="homepage",
    )
    assert len(contras2) == 1 and contras2[0]["is_contradictory"] is True

    # Real-world audit regressions: FAQ questions, deductible copy, polysemy, single vendor, 50-state footprint
    fp_findings, _, _ = analyze_page_for_workflows_and_evidence(
        sentences=[
            "Where can I submit a claim?",
            "Yes, when you file a claim on your policy, you are responsible for paying your deductible.",
            "Becoming an underwriting assistant is a great way to enter the insurance industry.",
            "We team up with Oracle's proven technology.",
            "Our tax-favored accounts document library supports transactions in all 50 states.",
            "Manage your claims administration relationship",
            "Report a claim online for all other RLI Products.",
            "to your account before proceeding to the policy changes page.",
        ],
        source_url="https://carrier.example/claims/help",
        page_title="Claims Help & Careers",
        page_type="claims",
    )
    # None of these should trigger DIRECT evidence or operational_hiring / high_volume_processing
    assert not any(f["evidence_level"] == "DIRECT" for f in fp_findings), fp_findings
    assert not any(f["finding_category"] in {"operational_hiring", "high_volume_processing", "multiple_systems"} for f in fp_findings), fp_findings
    # Same polysemy sentence on /careers MUST NOT trigger operational_hiring either
    fp_careers, _, _ = analyze_page_for_workflows_and_evidence(
        sentences=["Becoming an underwriting assistant is a great way to enter the insurance industry."],
        source_url="https://carrier.example/careers/openings",
        page_title="Careers",
        page_type="careers",
    )
    assert not any(f["finding_category"] == "operational_hiring" for f in fp_careers), fp_careers


def test_research_fit_score_no_credit_for_size_or_industry_alone():
    res = compute_research_fit_score(
        evidence_rows=[],
        signal_rows=[],
        platforms_found=[],
        scale_indicator="50,000 TX policies (2025)",
        employee_count=12000,
    )
    assert res["score"] == 0
    assert res["fit_tier"] == "insufficient_evidence"
    assert res["confidence"] == "none"


@pytest.mark.asyncio
@respx.mock
async def test_step2_end_to_end_research_profile_batch_override_weights_and_csv(client: AsyncClient):
    headers = await _auth(client)

    # 1. Create a verified-website company with rich operational evidence
    c1 = (
        await client.post(
            "/api/v1/companies",
            headers=headers,
            json={
                "name": "Summit Specialty MGA",
                "website": "https://summit-mga.example.com",
                "industry": "Insurance",
                "insurance_category": "mga",
                "scale_indicator": "250 active carrier appointments",
                "discovery_source": "manual",
            },
        )
    ).json()
    c1_id = c1["id"]

    # 2. Create a CIK-only company WITHOUT website to test alternative public lookup & needs_manual_verification
    c2 = (
        await client.post(
            "/api/v1/companies",
            headers=headers,
            json={
                "name": "Unlisted Filing Corp",
                "insurance_category": "pc_carrier",
                "external_id": "CIK:0000999888",
                "source_url": "https://www.sec.gov/edgar/browse/?CIK=0000999888",
                "discovery_source": "sec_edgar",
            },
        )
    ).json()
    c2_id = c2["id"]

    respx.get("https://summit-mga.example.com/robots.txt").mock(return_value=httpx.Response(404))
    respx.get(url__regex=r"^https://summit-mga\.example\.com/?$").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="""
            <html><head><title>Summit Specialty MGA</title></head><body>
              <a href="/careers/claims-processor">Careers</a>
              <p>Summit Specialty MGA underwrites commercial casualty programs across the United States.</p>
            </body></html>
            """,
        )
    )
    respx.get("https://summit-mga.example.com/careers/claims-processor").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="""
            <html><head><title>Claims Processor Job</title></head><body>
              <p>Our Claims Processor enters first notice of loss details, processes ACORD forms, and updates claims status across multiple carrier portals and legacy software using Applied Epic daily.</p>
              <p>Team members also reconcile monthly premium bordereaux and process thousands of claims every quarter.</p>
            </body></html>
            """,
        )
    )
    respx.route(host="summit-mga.example.com").mock(return_value=httpx.Response(404))

    # No Wikidata hit for c2, SEC returns metadata without website
    respx.get(WIKIDATA_API_URL).mock(return_value=httpx.Response(200, json={"search": []}))
    respx.get(SUBMISSIONS_URL.format(cik_padded="0000999888")).mock(
        return_value=httpx.Response(
            200,
            json={
                "name": "UNLISTED FILING CORP",
                "sicDescription": "Fire, Marine & Casualty Insurance",
                "tickers": ["UFC"],
                "exchanges": ["NYSE"],
                "filings": {"recent": {"form": ["10-K"], "filingDate": ["2025-02-14"]}},
            },
        )
    )

    # Run research on both companies
    r1 = await client.post(f"/api/v1/research/companies/{c1_id}/run?sync=true", headers=headers)
    assert r1.status_code == 200 and r1.json()["status"] == "completed"

    r2 = await client.post(f"/api/v1/research/companies/{c2_id}/run?sync=true", headers=headers)
    assert r2.status_code == 200

    # Verify structured 7-section profile for c1
    p1 = await client.get(f"/api/v1/research/companies/{c1_id}/profile", headers=headers)
    assert p1.status_code == 200
    pb = p1.json()
    assert pb["research_status"] == "completed"
    assert pb["research_score"] >= 80
    assert pb["research_fit_tier"] == "strong_fit"
    for sec in (
        "A_company_overview",
        "B_operational_overview",
        "C_technology_overview",
        "D_operational_problems_and_signals",
        "E_automation_opportunities",
        "F_research_quality",
        "G_final_conclusion",
    ):
        assert sec in pb["profile"]
    assert any(e["evidence_level"] == "DIRECT" for e in pb["evidence"])
    assert any(w["evidence_level"] == "HYPOTHESIS" for w in pb["workflows"])
    assert any(pl["name"] == "Applied Epic" for pl in pb["profile"]["C_technology_overview"]["identified_platforms"])

    # Verify c2 honestly marked needs_manual_verification (with SEC filing evidence preserved)
    p2 = (await client.get(f"/api/v1/research/companies/{c2_id}/profile", headers=headers)).json()
    assert p2["research_status"] == "needs_manual_verification"
    assert any(e["source_type"] == "sec_filing" for e in p2["evidence"])

    # Overview counts match DB
    ov = (await client.get("/api/v1/research/overview", headers=headers)).json()
    assert ov["total_companies"] == 2
    assert ov["with_direct_evidence"] == 1
    assert ov["strong_research_fit"] == 1
    assert ov["needs_manual_verification"] == 1

    # Filtered list
    strong = (await client.get("/api/v1/research/companies?fit_tier=strong_fit&evidence_strength=direct", headers=headers)).json()
    assert strong["total"] == 1 and strong["items"][0]["name"] == "Summit Specialty MGA"

    # Weights validation & update
    bad_w = await client.put(
        "/api/v1/research/config/weights",
        headers=headers,
        json={"workflow_relevance": 10, "evidence_strength": 10, "capability_fit": 10, "complexity_scale": 10, "tech_friction": 10},
    )
    assert bad_w.status_code == 400
    ok_w = await client.put(
        "/api/v1/research/config/weights",
        headers=headers,
        json={"workflow_relevance": 30, "evidence_strength": 25, "capability_fit": 20, "complexity_scale": 15, "tech_friction": 10},
    )
    assert ok_w.status_code == 200

    # Score override
    ovr = await client.post(
        f"/api/v1/research/companies/{c1_id}/score-override",
        headers=headers,
        json={"score": 72, "reason": "Manual reviewer noted one workflow may be outsourced"},
    )
    assert ovr.status_code == 200 and ovr.json()["research_fit_tier"] == "potential_fit"

    # Batch queue refresh_outdated
    batch = await client.post(
        "/api/v1/research/batch",
        headers=headers,
        json={"mode": "selected", "company_ids": [c1_id, c2_id]},
    )
    assert batch.status_code == 200 and batch.json()["jobs_queued"] == 2

    # Export CSV
    csv_resp = await client.get("/api/v1/research/export.csv", headers=headers)
    assert csv_resp.status_code == 200
    header = csv_resp.text.splitlines()[0]
    for col in ("research_score", "research_fit_tier", "identified_workflows", "research_conclusion", "source_urls"):
        assert col in header
