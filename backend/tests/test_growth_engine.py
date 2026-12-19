"""Comprehensive automated tests for RamAIn Growth Engine backend."""

import httpx
import pytest
import respx

from app.core.config import get_settings


async def _register_and_auth(client: httpx.AsyncClient, email: str = "lead@ramain.ai"):
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Taylor Growth",
            "team_name": "RamAIn GTM",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return data, headers


@pytest.mark.asyncio
async def test_health_and_auth_rbac(client: httpx.AsyncClient):
    health = await client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] in {"ok", "degraded"}

    reg_data, admin_headers = await _register_and_auth(client)
    assert reg_data["user"]["role"] == "admin"

    # Unauthenticated access rejected
    unauth = await client.get("/api/v1/companies")
    assert unauth.status_code == 401

    # Invite a read-only viewer and verify RBAC blocks write operations
    inv = await client.post(
        "/api/v1/auth/team/invite",
        headers=admin_headers,
        json={
            "email": "viewer@ramain.ai",
            "full_name": "Read Only Viewer",
            "role": "viewer",
            "password": "ViewerPassword123!",
        },
    )
    assert inv.status_code == 201

    login_viewer = await client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@ramain.ai", "password": "ViewerPassword123!"},
    )
    assert login_viewer.status_code == 200
    viewer_headers = {"Authorization": f"Bearer {login_viewer.json()['access_token']}"}

    blocked = await client.post(
        "/api/v1/companies",
        headers=viewer_headers,
        json={"name": "Blocked Co", "website": "https://blockedco.com"},
    )
    assert blocked.status_code == 403


@pytest.mark.asyncio
async def test_company_import_deduplication_and_csv(client: httpx.AsyncClient):
    _, headers = await _register_and_auth(client, "discovery@ramain.ai")

    # Create single company
    c1 = await client.post(
        "/api/v1/companies",
        headers=headers,
        json={
            "name": "Beacon MGA",
            "website": "https://www.beaconmga.com/",
            "industry": "Insurance",
            "country": "United States",
            "employee_count": 180,
        },
    )
    assert c1.status_code == 201
    assert c1.json()["domain"] == "beaconmga.com"

    # Duplicate domain rejected on single create
    c_dup = await client.post(
        "/api/v1/companies",
        headers=headers,
        json={"name": "Beacon Duplicate", "website": "http://beaconmga.com/about"},
    )
    assert c_dup.status_code == 409

    # Batch URL import deduplicates beaconmga.com and rejects LinkedIn scraping
    batch = await client.post(
        "/api/v1/discovery/import-urls",
        headers=headers,
        json={
            "items": [
                {"url": "https://beaconmga.com", "industry": "Insurance"},
                {"url": "https://pacificclaims.com", "industry": "Insurance"},
                {"url": "https://linkedin.com/company/bad", "industry": "Insurance"},
            ],
            "trigger_research": False,
        },
    )
    assert batch.status_code == 200
    b_data = batch.json()
    assert b_data["imported_count"] == 1
    assert b_data["duplicate_count"] == 1
    assert b_data["error_count"] == 1

    # CSV upload import
    csv_bytes = b"name,website,industry,country,employee_count\nMeridian Mortgage,https://meridianmortgage.com,Financial Services,United States,250\nBeacon Dupe,https://beaconmga.com,Insurance,United States,180\n"
    csv_resp = await client.post(
        "/api/v1/discovery/import-csv",
        headers=headers,
        files={"file": ("prospects.csv", csv_bytes, "text/csv")},
    )
    assert csv_resp.status_code == 200
    assert csv_resp.json()["imported_count"] == 1
    assert csv_resp.json()["duplicate_count"] == 1


@pytest.mark.asyncio
@respx.mock
async def test_public_research_evidence_scoring_and_outreach_flow(client: httpx.AsyncClient):
    _, headers = await _register_and_auth(client, "research@ramain.ai")

    comp_resp = await client.post(
        "/api/v1/companies",
        headers=headers,
        json={
            "name": "Apex Underwriting Partners",
            "website": "https://apexuw.example.com",
            "industry": "Insurance",
            "country": "United States",
            "employee_count": 220,
        },
    )
    assert comp_resp.status_code == 201
    company_id = comp_resp.json()["id"]

    # Mock permitted public web pages (specific paths registered before root path)
    respx.get("https://apexuw.example.com/robots.txt").mock(return_value=httpx.Response(404))
    respx.get("https://apexuw.example.com/careers").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="""
            <html><head><title>Careers at Apex</title></head><body>
              <p>We are actively hiring an Insurance Operations Coordinator and Claims Processor for high-volume back-office document processing.</p>
            </body></html>
            """,
        )
    )
    respx.get("https://apexuw.example.com/leadership").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="""
            <html><head><title>Leadership</title></head><body>
              <div>Elena Vance | Head of Insurance Operations</div>
            </body></html>
            """,
        )
    )
    respx.get(url__regex=r"^https://apexuw\.example\.com/?$").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="""
            <html><head><title>Apex Underwriting</title></head><body>
              <a href="/careers">Careers</a>
              <a href="/leadership">Leadership</a>
              <p>Our underwriting teams handle thousands of applications and claims processing across multiple carrier portals and legacy software every month.</p>
              <p>Staff perform manual data entry and spreadsheet reconciliation between broker submissions and carrier systems.</p>
            </body></html>
            """,
        )
    )
    # Catch any fallback candidate paths
    respx.route(host="apexuw.example.com").mock(return_value=httpx.Response(404))

    job_resp = await client.post(f"/api/v1/research/companies/{company_id}/run?sync=true", headers=headers)
    assert job_resp.status_code == 200
    job = job_resp.json()
    assert job["status"] == "completed"
    assert job["evidence_found"] >= 3
    assert job["signals_found"] >= 3

    # Verify CompanyDetail cleanly separates Evidence and OperationalSignals
    detail = await client.get(f"/api/v1/companies/{company_id}", headers=headers)
    assert detail.status_code == 200
    detail_data = detail.json()
    assert len(detail_data["evidence"]) >= 3
    assert len(detail_data["signals"]) >= 3
    assert detail_data["lead_score"] >= 75
    assert detail_data["priority"] == "high"

    lead_id = detail_data["lead_id"]

    # Check score history and human override audit trail
    override = await client.post(
        f"/api/v1/leads/{lead_id}/override",
        headers=headers,
        json={"score": 88, "reason": "Confirmed multi-portal ACORD workflow on discovery"},
    )
    assert override.status_code == 200
    assert override.json()["current_score"] == 88
    assert override.json()["is_manual_override"] is True

    history = await client.get(f"/api/v1/leads/{lead_id}/score-history", headers=headers)
    assert history.status_code == 200
    assert len(history.json()) >= 2

    # Recommend titles and add a contact
    titles = await client.get(f"/api/v1/contacts/recommend-titles/{company_id}", headers=headers)
    assert titles.status_code == 200
    assert "Head of Insurance Operations" in titles.json()

    contact_resp = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={
            "company_id": company_id,
            "full_name": "Marcus Chen",
            "job_title": "VP of Operations",
            "email": "marcus@apexuw.example.com",
            "verification_status": "user_verified",
            "associated_workflow": "Broker-carrier portal transfer",
        },
    )
    assert contact_resp.status_code == 201

    # Generate outreach draft -> must require approval before marking sent
    draft_resp = await client.post(
        "/api/v1/outreach/generate",
        headers=headers,
        json={"company_id": company_id, "contact_id": contact_resp.json()["id"]},
    )
    assert draft_resp.status_code == 201
    draft_id = draft_resp.json()["id"]
    assert len(draft_resp.json()["evidence_used"]) >= 1

    cannot_send = await client.post(f"/api/v1/outreach/drafts/{draft_id}/mark-sent", headers=headers)
    assert cannot_send.status_code == 400

    approved = await client.post(f"/api/v1/outreach/drafts/{draft_id}/approve", headers=headers)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    sent = await client.post(f"/api/v1/outreach/drafts/{draft_id}/mark-sent", headers=headers)
    assert sent.status_code == 200
    assert sent.json()["status"] == "sent_manual"

    replied = await client.post(
        f"/api/v1/outreach/drafts/{draft_id}/reply",
        headers=headers,
        json={"sentiment": "positive", "summary": "Booked 20-min intro call", "meeting_booked": True},
    )
    assert replied.status_code == 200
    assert replied.json()["status"] == "replied"

    # Pipeline stage transition + deal value
    stage_update = await client.patch(
        f"/api/v1/pipeline/leads/{lead_id}/stage",
        headers=headers,
        json={"pipeline_stage": "opportunity", "deal_value_usd": 48000},
    )
    assert stage_update.status_code == 200

    # Dashboard & CSV Exports reflect real DB state
    dash = await client.get("/api/v1/analytics/dashboard", headers=headers)
    assert dash.status_code == 200
    dash_data = dash.json()
    assert dash_data["total_companies"] == 1
    assert dash_data["emails_sent"] == 1
    assert dash_data["positive_replies"] == 1
    assert dash_data["opportunities"] == 1

    leads_csv = await client.get("/api/v1/reports/export/leads.csv", headers=headers)
    assert leads_csv.status_code == 200
    assert "Apex Underwriting Partners" in leads_csv.text


@pytest.mark.asyncio
@respx.mock
async def test_integrations_hubspot_sync_and_apollo_error_handling(client: httpx.AsyncClient, monkeypatch):
    _, headers = await _register_and_auth(client, "integrations@ramain.ai")

    comp_resp = await client.post(
        "/api/v1/companies",
        headers=headers,
        json={"name": "CareCycle RCM", "website": "https://carecyclercm.com", "industry": "Pharma & Healthcare Operations"},
    )
    company_id = comp_resp.json()["id"]

    await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={
            "company_id": company_id,
            "full_name": "Priya Patel",
            "job_title": "VP of Revenue Cycle",
            "email": "priya@carecyclercm.com",
        },
    )

    # Test missing Apollo credentials graceful error (never wastes credits)
    apollo_missing = await client.post(
        "/api/v1/integrations/apollo/people-search",
        headers=headers,
        json={"company_id": company_id, "titles": ["VP of Operations"]},
    )
    assert apollo_missing.status_code == 400

    # Simulate Apollo 403 free-tier plan restriction via mocked HTTP
    monkeypatch.setenv("APOLLO_API_KEY", "fake-apollo-test-key")
    get_settings.cache_clear()

    respx.post("https://api.apollo.io/api/v1/mixed_people/api_search").mock(
        return_value=httpx.Response(403, json={"error": "Plan upgrade required"})
    )
    apollo_403 = await client.post(
        "/api/v1/integrations/apollo/people-search",
        headers=headers,
        json={"company_id": company_id, "titles": ["COO"]},
    )
    assert apollo_403.status_code == 400
    assert "restricted" in apollo_403.json()["detail"].lower()

    # Simulate HubSpot sync with mocked HubSpot v3 endpoints
    monkeypatch.setenv("HUBSPOT_ACCESS_TOKEN", "fake-hubspot-token")
    get_settings.cache_clear()

    respx.post("https://api.hubapi.com/crm/v3/objects/companies/search").mock(
        return_value=httpx.Response(200, json={"results": []})
    )
    respx.post("https://api.hubapi.com/crm/v3/objects/companies").mock(
        return_value=httpx.Response(201, json={"id": "hs-comp-901"})
    )
    respx.post("https://api.hubapi.com/crm/v3/objects/contacts/search").mock(
        return_value=httpx.Response(200, json={"results": []})
    )
    respx.post("https://api.hubapi.com/crm/v3/objects/contacts").mock(
        return_value=httpx.Response(201, json={"id": "hs-cont-501"})
    )
    respx.post("https://api.hubapi.com/crm/v3/associations/contacts/companies/batch/create").mock(
        return_value=httpx.Response(201, json={"results": []})
    )

    hs_sync = await client.post(
        "/api/v1/integrations/hubspot/sync",
        headers=headers,
        json={"company_id": company_id, "sync_contacts": True},
    )
    assert hs_sync.status_code == 200
    assert hs_sync.json()["hubspot_company_id"] == "hs-comp-901"
    assert hs_sync.json()["contacts_synced"] == 1

    # Reset settings cache after monkeypatch
    monkeypatch.delenv("APOLLO_API_KEY", raising=False)
    monkeypatch.delenv("HUBSPOT_ACCESS_TOKEN", raising=False)
    get_settings.cache_clear()
