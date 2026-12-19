"""Security, tenant-isolation, accuracy, webhook, and integration regression tests."""

import httpx
import pytest
import respx

from app.core.config import Settings, get_settings
from app.core.security import sign_webhook_payload
from app.core.url_safety import sanitize_csv_cell, validate_public_http_url
from app.integrations.posthog.adapter import sanitize_analytics_properties
from app.services.research import analyze_sentences_for_signals, extract_public_leadership_contacts


async def _register(client: httpx.AsyncClient, email: str, team_name: str):
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": "Audit User", "team_name": team_name},
    )
    assert r.status_code == 201, r.text
    d = r.json()
    return d, {"Authorization": f"Bearer {d['access_token']}"}


@pytest.mark.asyncio
async def test_cross_tenant_isolation_and_idor_fixes(client: httpx.AsyncClient):
    team_a, headers_a = await _register(client, "teama@ramain.ai", "Team A")
    team_b, headers_b = await _register(client, "teamb@ramain.ai", "Team B")

    # Team A creates company, evidence, contact, and draft
    comp_a = await client.post(
        "/api/v1/companies",
        headers=headers_a,
        json={"name": "Alpha Carrier", "website": "https://alphacarrier.example.com", "industry": "Insurance"},
    )
    assert comp_a.status_code == 201
    comp_a_id = comp_a.json()["id"]
    lead_a_id = comp_a.json()["lead_id"]

    ev_a = await client.post(
        f"/api/v1/evidence/companies/{comp_a_id}",
        headers=headers_a,
        json={
            "source_url": "https://alphacarrier.example.com/careers",
            "observed_fact": "Job mentions manual data entry",
            "excerpt": "Claims processor performs manual data entry across multiple carrier portals.",
            "reanalyze_signals": True,
        },
    )
    assert ev_a.status_code == 201
    signals_a = (await client.get(f"/api/v1/signals?company_id={comp_a_id}", headers=headers_a)).json()
    assert len(signals_a) >= 1
    sig_a_id = signals_a[0]["id"]

    # Team B cannot read Team A's company, evidence, signals, or score-history
    assert (await client.get(f"/api/v1/companies/{comp_a_id}", headers=headers_b)).status_code == 404
    assert (await client.get(f"/api/v1/leads/{lead_a_id}/score-history", headers=headers_b)).status_code == 404
    assert (await client.get(f"/api/v1/evidence?company_id={comp_a_id}", headers=headers_b)).json() == []
    assert (await client.get(f"/api/v1/signals?company_id={comp_a_id}", headers=headers_b)).json() == []

    # Team B cannot hijack Team A's existing user via /auth/team/invite
    hijack = await client.post(
        "/api/v1/auth/team/invite",
        headers=headers_b,
        json={"email": "teama@ramain.ai", "full_name": "Hijack Attempt", "role": "admin"},
    )
    assert hijack.status_code == 409

    # Team B cannot attach Team A's company_id or lead_id to tasks/notes
    assert (
        await client.post("/api/v1/tasks", headers=headers_b, json={"title": "IDOR", "company_id": comp_a_id})
    ).status_code == 404
    assert (
        await client.post("/api/v1/notes", headers=headers_b, json={"content": "IDOR", "lead_id": lead_a_id})
    ).status_code == 404

    # Team B generates draft on its own company passing Team A's signal_id -> must NOT leak Team A's signal
    comp_b = await client.post(
        "/api/v1/companies",
        headers=headers_b,
        json={"name": "Beta Logistics", "website": "https://betalogistics.example.com", "industry": "Enterprise Operations"},
    )
    draft_b = await client.post(
        "/api/v1/outreach/generate",
        headers=headers_b,
        json={"company_id": comp_b.json()["id"], "signal_id": sig_a_id},
    )
    assert draft_b.status_code == 201
    assert "carrier portal" not in draft_b.json()["targeting_reason"].lower()
    # And draft with zero evidence must NOT fabricate a quoted observation
    assert 'noticed: "' not in draft_b.json()["email_body"]
    assert "No direct public evidence" in draft_b.json()["targeting_reason"]


def test_ssrf_and_csv_formula_sanitization_and_prod_secrets():
    for bad_url in [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8000/health",
        "http://10.0.0.1/admin",
        "file:///etc/passwd",
    ]:
        with pytest.raises(ValueError):
            validate_public_http_url(bad_url, allow_localhost=False)

    # Localhost allowed explicitly only for local self-hosted n8n
    assert validate_public_http_url("http://localhost:5678/webhook", allow_localhost=True)

    # NAT64 unwrapping: public IPv4 inside NAT64 allowed; metadata IPv4 inside NAT64 blocked
    from app.core.url_safety import _is_unsafe_ip
    assert _is_unsafe_ip("64:ff9b::c631:1790") is False  # 198.49.23.144
    assert _is_unsafe_ip("64:ff9b::a9fe:a9fe") is True   # 169.254.169.254
    assert _is_unsafe_ip("::ffff:127.0.0.1") is True     # loopback mapped

    # CSV formula injection neutralized
    assert sanitize_csv_cell("=CMD|' /C calc'!A0").startswith("'")
    assert sanitize_csv_cell("+SUM(A1:A2)").startswith("'")
    assert sanitize_csv_cell("@evil").startswith("'")
    assert sanitize_csv_cell("Safe Company Name") == "Safe Company Name"

    # Production secret fail-closed
    prod_bad = Settings(app_env="production", secret_key="dev-insecure-secret-change-in-production")
    with pytest.raises(RuntimeError):
        prod_bad.validate_production_secrets()


def test_recursive_posthog_pii_scrubbing():
    payload = {
        "company_id": "abc",
        "industry": "Insurance",
        "email": "private@example.com",
        "nested": {
            "contact_name": "Secret Person",
            "access_token": "tok_live",
            "count": 3,
            "items": [{"summary": "private reply text", "score": 82}],
        },
    }
    clean = sanitize_analytics_properties(payload)
    assert "email" not in clean
    assert "contact_name" not in clean["nested"]
    assert "access_token" not in clean["nested"]
    assert clean["nested"]["count"] == 3
    assert clean["nested"]["items"] == [{"score": 82}]


def test_research_negation_filter_and_leadership_false_positive_filter():
    # Vendor marketing claim that *eliminates* manual entry must NOT trigger manual workflow pain
    signals = analyze_sentences_for_signals(
        [
            "Our modern platform eliminates manual data entry and replaces spreadsheets automatically.",
            "Download our free PDF brochure covering nationwide insurance solutions.",
        ],
        "https://vendor.example.com",
        "homepage",
    )
    assert signals == []

    # Leadership parser ignores non-name marketing headings and captures real leaf card
    html = """
    <div><div>Our Team | Meet our CEO</div></div>
    <article><span>Marcus Rivera</span> | <span>VP of Operations</span></article>
    """
    contacts = extract_public_leadership_contacts(html)
    assert contacts == [("Marcus Rivera", "VP of Operations")]


@pytest.mark.asyncio
async def test_soft_delete_reimport_and_outreach_state_machine(client: httpx.AsyncClient):
    _, headers = await _register(client, "lifecycle@ramain.ai", "Lifecycle Team")

    c1 = await client.post(
        "/api/v1/companies",
        headers=headers,
        json={"name": "Clearwater TPA", "website": "https://clearwatertpa.example.com", "industry": "Insurance"},
    )
    cid = c1.json()["id"]
    assert (await client.delete(f"/api/v1/companies/{cid}", headers=headers)).status_code == 200

    # Re-importing soft-deleted domain must restore cleanly (no 500 IntegrityError)
    c2 = await client.post(
        "/api/v1/companies",
        headers=headers,
        json={"name": "Clearwater TPA Restored", "website": "https://clearwatertpa.example.com", "industry": "Insurance"},
    )
    assert c2.status_code == 201
    assert c2.json()["id"] == cid

    # Outreach state machine enforcement
    d = (await client.post("/api/v1/outreach/generate", headers=headers, json={"company_id": cid})).json()
    did = d["id"]

    # Cannot log reply before sending
    assert (
        await client.post(
            f"/api/v1/outreach/drafts/{did}/reply",
            headers=headers,
            json={"sentiment": "positive", "summary": "Early reply"},
        )
    ).status_code == 400

    assert (await client.post(f"/api/v1/outreach/drafts/{did}/approve", headers=headers)).status_code == 200
    # Cannot approve twice
    assert (await client.post(f"/api/v1/outreach/drafts/{did}/approve", headers=headers)).status_code == 400
    assert (await client.post(f"/api/v1/outreach/drafts/{did}/mark-sent", headers=headers)).status_code == 200
    # Cannot edit sent message
    assert (
        await client.patch(f"/api/v1/outreach/drafts/{did}", headers=headers, json={"subject": "Mutated"})
    ).status_code == 400

    # Contacts CSV rejects non-CSV file
    bad_csv = await client.post(
        "/api/v1/contacts/import-csv",
        headers=headers,
        files={"file": ("malware.exe", b"nope", "application/octet-stream")},
    )
    assert bad_csv.status_code == 400

    # Companies CSV export works
    export_resp = await client.get("/api/v1/reports/export/companies.csv", headers=headers)
    assert export_resp.status_code == 200
    assert "Clearwater TPA Restored" in export_resp.text


@pytest.mark.asyncio
async def test_webhooks_fail_closed_and_verify_clay_signature(client: httpx.AsyncClient, monkeypatch):
    team_data, headers = await _register(client, "wh@ramain.ai", "Webhook Team")
    team_id = team_data["user"]["team_id"]
    await client.post(
        "/api/v1/companies",
        headers=headers,
        json={"name": "Summit MGA", "website": "https://summitmga.example.com", "industry": "Insurance"},
    )

    # Unconfigured secrets -> 503 fail-closed (isolated from local backend/.env)
    monkeypatch.setattr(get_settings(), "n8n_webhook_secret", "")
    monkeypatch.setattr(get_settings(), "clay_webhook_secret", "")
    assert (await client.post("/api/v1/webhooks/n8n/callback", json={"action": "check_follow_ups_due"})).status_code == 503
    assert (await client.post(f"/api/v1/webhooks/clay/{team_id}", json={"domain": "summitmga.example.com"})).status_code == 503

    # Configured secret -> rejects wrong signature, accepts valid X-Clay-Signature
    monkeypatch.setenv("CLAY_WEBHOOK_SECRET", "clay-test-secret-1234")
    monkeypatch.setenv("N8N_WEBHOOK_SECRET", "n8n-real-secret-1234")
    get_settings.cache_clear()

    raw_body = b'{"domain":"summitmga.example.com","employee_count":350}'
    assert (
        await client.post(
            f"/api/v1/webhooks/clay/{team_id}",
            content=raw_body,
            headers={"Content-Type": "application/json", "X-Clay-Signature": "wrong"},
        )
    ).status_code == 401

    good_sig = sign_webhook_payload(raw_body, "clay-test-secret-1234")
    ok_clay = await client.post(
        f"/api/v1/webhooks/clay/{team_id}",
        content=raw_body,
        headers={"Content-Type": "application/json", "X-Clay-Signature": good_sig},
    )
    assert ok_clay.status_code == 200

    assert (
        await client.post(
            "/api/v1/webhooks/n8n/callback",
            json={"action": "check_follow_ups_due"},
            headers={"X-RamAIn-Webhook-Secret": "wrong"},
        )
    ).status_code == 401
    assert (
        await client.post(
            "/api/v1/webhooks/n8n/callback",
            json={"action": "check_follow_ups_due"},
            headers={"X-RamAIn-Webhook-Secret": "n8n-real-secret-1234"},
        )
    ).status_code == 200

    # SSRF rejected when saving integration webhook_url
    ssrf_resp = await client.patch(
        "/api/v1/integrations/clay",
        headers=headers,
        json={"config": {"webhook_url": "http://169.254.169.254/latest/meta-data/"}},
    )
    assert ssrf_resp.status_code == 400

    monkeypatch.delenv("CLAY_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("N8N_WEBHOOK_SECRET", raising=False)
    get_settings.cache_clear()


@pytest.mark.asyncio
@respx.mock
async def test_apollo_api_search_zero_credit_and_hubspot_deal_sync(client: httpx.AsyncClient, monkeypatch):
    _, headers = await _register(client, "apollo@ramain.ai", "Apollo Team")
    comp = (
        await client.post(
            "/api/v1/companies",
            headers=headers,
            json={"name": "Ironclad Broker", "website": "https://ironcladbroker.example.com", "industry": "Insurance"},
        )
    ).json()
    cid = comp["id"]

    monkeypatch.setenv("APOLLO_API_KEY", "fake-apollo-key")
    monkeypatch.setenv("HUBSPOT_ACCESS_TOKEN", "fake-hs-key")
    get_settings.cache_clear()

    respx.post("https://api.apollo.io/api/v1/mixed_companies/search").mock(
        return_value=httpx.Response(
            200,
            json={
                "organizations": [
                    {
                        "id": "org-1",
                        "name": "Ironclad Broker",
                        "primary_domain": "ironcladbroker.example.com",
                        "website_url": "https://ironcladbroker.example.com",
                        "industry": "insurance",
                        "country": "United States",
                        "estimated_num_employees": 140,
                    }
                ],
                "pagination": {"page": 1, "per_page": 25, "total_entries": 1, "total_pages": 1},
            },
        )
    )
    ds = await client.post(
        "/api/v1/discovery/search",
        headers=headers,
        json={"source": "apollo", "industry": "Insurance", "country": "United States", "size_band": "51-200"},
    )
    assert ds.status_code == 200
    assert ds.json()["results"][0]["already_imported"] is True

    # api_search returns obfuscated contact with 0 credit deduction and unverified status
    respx.post("https://api.apollo.io/api/v1/mixed_people/api_search").mock(
        return_value=httpx.Response(
            200,
            json={
                "people": [
                    {"id": "p-1", "first_name": "Dana", "last_name_obfuscated": "Sm***h", "title": "COO"}
                ]
            },
        )
    )
    ps = await client.post(
        "/api/v1/integrations/apollo/people-search",
        headers=headers,
        json={"company_id": cid, "titles": ["COO"]},
    )
    assert ps.status_code == 200
    assert ps.json()["contacts_saved"] == 1
    contacts = (await client.get(f"/api/v1/contacts?company_id={cid}", headers=headers)).json()["items"]
    assert contacts[0]["verification_status"] == "unverified"

    # HubSpot deal + company sync
    await client.post(
        "/api/v1/pipeline/deals",
        headers=headers,
        json={"lead_id": comp["lead_id"], "title": "Ironclad Deal", "value_usd": 36000},
    )
    respx.post("https://api.hubapi.com/crm/v3/objects/companies/search").mock(return_value=httpx.Response(200, json={"results": []}))
    respx.post("https://api.hubapi.com/crm/v3/objects/companies").mock(return_value=httpx.Response(201, json={"id": "hs-c-1"}))
    respx.post("https://api.hubapi.com/crm/v3/objects/deals").mock(return_value=httpx.Response(201, json={"id": "hs-d-1"}))

    hs = await client.post(
        "/api/v1/integrations/hubspot/sync",
        headers=headers,
        json={"company_id": cid, "sync_contacts": False, "sync_deal": True},
    )
    assert hs.status_code == 200
    assert hs.json()["deals_synced"] == 1

    monkeypatch.delenv("APOLLO_API_KEY", raising=False)
    monkeypatch.delenv("HUBSPOT_ACCESS_TOKEN", raising=False)
    get_settings.cache_clear()


@pytest.mark.asyncio
@respx.mock
async def test_research_rerun_does_not_inflate_score_or_duplicate_signals(client: httpx.AsyncClient):
    _, headers = await _register(client, "dedupresearch@ramain.ai", "Dedup Team")
    cid = (
        await client.post(
            "/api/v1/companies",
            headers=headers,
            json={"name": "Northstar MGA", "website": "https://northstarmga.example.com", "industry": "Insurance"},
        )
    ).json()["id"]

    respx.get("https://northstarmga.example.com/robots.txt").mock(return_value=httpx.Response(404))
    respx.get(url__regex=r"^https://northstarmga\.example\.com/?$").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html><body><p>Our staff handle manual data entry across broker portal logins every day.</p></body></html>",
        )
    )
    respx.route(host="northstarmga.example.com").mock(return_value=httpx.Response(404))

    await client.post(f"/api/v1/research/companies/{cid}/run?sync=true", headers=headers)
    d1 = (await client.get(f"/api/v1/companies/{cid}", headers=headers)).json()

    await client.post(f"/api/v1/research/companies/{cid}/run?sync=true", headers=headers)
    d2 = (await client.get(f"/api/v1/companies/{cid}", headers=headers)).json()

    assert len(d1["sources"]) == len(d2["sources"])
    assert len(d1["signals"]) == len(d2["signals"])
    assert d1["lead_score"] == d2["lead_score"]
