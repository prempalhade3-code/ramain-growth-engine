"""Focused mocked tests for Apollo & Clay adapters, routes, dedup, verification integrity & workflow linkage."""

import hmac
import hashlib
import json

import httpx
import pytest
import respx
from httpx import AsyncClient

from app.core.config import get_settings
from app.integrations.apollo.adapter import APOLLO_BASE_URL, ApolloAdapter
from app.integrations.clay.adapter import ClayAdapter


@pytest.mark.asyncio
async def test_apollo_missing_and_invalid_key_and_rate_limit():
    # Missing key
    a_empty = ApolloAdapter(api_key="")
    res_empty = await a_empty.test_connection()
    assert res_empty.ok is False
    assert "APOLLO_API_KEY" in res_empty.message

    # Invalid key (401)
    a = ApolloAdapter(api_key="bad-key")
    with respx.mock:
        respx.get(f"{APOLLO_BASE_URL}/auth/health").mock(return_value=httpx.Response(401))
        res_401 = await a.test_connection()
        assert res_401.ok is False
        assert res_401.error_code == "401"
        assert res_401.details.get("blocked") is True

    # Rate limit (429) on people search
    with respx.mock:
        respx.post(f"{APOLLO_BASE_URL}/mixed_people/api_search").mock(
            return_value=httpx.Response(429, headers={"retry-after": "30"})
        )
        res_429 = await a.search_contacts({"domain": "acme.com", "titles": ["COO"]})
        assert res_429.ok is False
        assert res_429.error_code == "429"
        assert "rate limit" in res_429.message.lower()


@pytest.mark.asyncio
async def test_apollo_company_and_contact_search_never_marks_verified():
    adapter = ApolloAdapter(api_key="test-apollo-key")
    with respx.mock:
        comp_route = respx.post(f"{APOLLO_BASE_URL}/mixed_companies/search").mock(
            return_value=httpx.Response(
                200,
                json={
                    "organizations": [
                        {
                            "id": "org-1",
                            "name": "Beacon Mutual",
                            "primary_domain": "beaconmutual.example.com",
                            "website_url": "https://beaconmutual.example.com",
                            "industry": "Insurance",
                            "city": "Warwick",
                            "state": "RI",
                            "country": "United States",
                            "estimated_num_employees": 350,
                        }
                    ],
                    "pagination": {"page": 2, "per_page": 10, "total_entries": 25, "total_pages": 3},
                },
            )
        )
        c_res = await adapter.search_companies(
            {"industry": "Insurance", "country": "United States", "size_band": "201-500", "page": 2, "per_page": 10}
        )
        assert c_res.ok is True
        assert c_res.credits_consumed == 0
        assert c_res.details["page"] == 2
        assert c_res.details["total_pages"] == 3
        sent_body = json.loads(comp_route.calls.last.request.content.decode())
        assert sent_body["organization_num_employees_ranges"] == ["201,500"]
        assert sent_body["organization_locations"] == ["United States"]

        ppl_route = respx.post(f"{APOLLO_BASE_URL}/mixed_people/api_search").mock(
            return_value=httpx.Response(
                200,
                json={
                    "people": [
                        {
                            "id": "p-1",
                            "first_name": "Elena",
                            "last_name": "Gomez",
                            "title": "Director of Claims Operations",
                            "email": "elena.gomez@beaconmutual.example.com",
                            "linkedin_url": "https://linkedin.com/in/example",
                        },
                        {
                            "id": "p-2",
                            "first_name": "Sam",
                            "last_name_obfuscated": "R***",
                            "title": "VP of Operations",
                            "email": "email_not_unlocked@domain.com",
                        },
                    ],
                    "pagination": {"page": 1, "per_page": 10, "total_entries": 2, "total_pages": 1},
                },
            )
        )
        p_res = await adapter.search_contacts(
            {
                "domain": "beaconmutual.example.com",
                "titles": ["Director of Claims Operations"],
                "seniorities": ["director", "vp"],
                "department": "Claims Operations",
                "location": "United States",
            }
        )
        assert p_res.ok is True
        assert len(p_res.data) == 2
        # CRITICAL: Apollo-returned contacts MUST stay unverified
        assert all(c["verification_status"] == "unverified" for c in p_res.data)
        assert p_res.data[1]["email"] is None
        sent_ppl = json.loads(ppl_route.calls.last.request.content.decode())
        assert sent_ppl["person_locations"] == ["United States"]
        assert sent_ppl["person_seniorities"] == ["director", "vp"]
        assert sent_ppl["q_keywords"] == "Claims Operations"


@pytest.mark.asyncio
async def test_apollo_and_clay_end_to_end_routes_and_dedup(client: AsyncClient, monkeypatch):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "int_test_operator@ramain.ai",
            "password": "StrongTestPassword123!",
            "full_name": "Integration Tester",
            "team_name": "Apollo Clay Test Team",
        },
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    team_id = reg.json()["user"]["team_id"]

    settings = get_settings()
    monkeypatch.setattr(settings, "apollo_api_key", "mock-apollo-key")
    monkeypatch.setattr(settings, "clay_webhook_url", "https://api.clay.com/v3/sources/webhook/mock-hook")
    monkeypatch.setattr(settings, "clay_webhook_secret", "super-secret-clay-hmac-key")

    with respx.mock:
        # 1. Apollo company search & import
        respx.post(f"{APOLLO_BASE_URL}/mixed_companies/search").mock(
            return_value=httpx.Response(
                200,
                json={
                    "organizations": [
                        {
                            "id": "org-apollo-1",
                            "name": "Meridian Claims Group",
                            "primary_domain": "meridianclaims.example.com",
                            "website_url": "https://meridianclaims.example.com",
                            "industry": "Insurance",
                            "city": "Austin",
                            "state": "TX",
                            "country": "United States",
                        }
                    ],
                    "pagination": {"page": 1, "per_page": 10, "total_entries": 1, "total_pages": 1},
                },
            )
        )
        cs_1 = await client.post(
            "/api/v1/integrations/apollo/company-search",
            headers=headers,
            json={"industry": "Insurance", "keywords": ["claims"], "import_results": True},
        )
        assert cs_1.status_code == 200, cs_1.text
        assert cs_1.json()["created_count"] == 1
        assert cs_1.json()["skipped_duplicates"] == 0

        # Duplicate import is skipped cleanly
        cs_2 = await client.post(
            "/api/v1/integrations/apollo/company-search",
            headers=headers,
            json={"industry": "Insurance", "keywords": ["claims"], "import_results": True},
        )
        assert cs_2.status_code == 200
        assert cs_2.json()["created_count"] == 0
        assert cs_2.json()["skipped_duplicates"] == 1

        # Fetch created company id
        comps = (await client.get("/api/v1/companies", headers=headers)).json()["items"]
        comp_id = next(c["id"] for c in comps if c["domain"] == "meridianclaims.example.com")

        # 2. Apollo decision-maker search
        respx.post(f"{APOLLO_BASE_URL}/mixed_people/api_search").mock(
            return_value=httpx.Response(
                200,
                json={
                    "people": [
                        {
                            "id": "ap-person-1",
                            "first_name": "Maya",
                            "last_name": "Chen",
                            "title": "Director of Claims Operations",
                            "email": "maya.chen@meridianclaims.example.com",
                        }
                    ],
                    "pagination": {"page": 1, "per_page": 10, "total_entries": 1, "total_pages": 1},
                },
            )
        )
        ps_1 = await client.post(
            "/api/v1/integrations/apollo/people-search",
            headers=headers,
            json={"company_id": comp_id, "titles": ["Director of Claims Operations"]},
        )
        assert ps_1.status_code == 200, ps_1.text
        assert ps_1.json()["created_count"] == 1
        assert ps_1.json()["skipped_duplicates"] == 0

        # Repeat people search skips duplicate
        ps_2 = await client.post(
            "/api/v1/integrations/apollo/people-search",
            headers=headers,
            json={"company_id": comp_id, "titles": ["Director of Claims Operations"]},
        )
        assert ps_2.status_code == 200
        assert ps_2.json()["created_count"] == 0
        assert ps_2.json()["skipped_duplicates"] == 1

        # Verify Apollo contact remained unverified
        contacts = (await client.get(f"/api/v1/contacts?company_id={comp_id}", headers=headers)).json()["items"]
        assert len(contacts) == 1
        assert contacts[0]["verification_status"] == "unverified"
        assert contacts[0]["data_source"] == "apollo"

        # 3. Clay outbound webhook push includes auth header, idempotency key & enriched metadata
        clay_route = respx.post("https://api.clay.com/v3/sources/webhook/mock-hook").mock(
            return_value=httpx.Response(200, json={"ok": True})
        )
        push_res = await client.post(
            "/api/v1/integrations/clay/push",
            headers=headers,
            json={"company_ids": [comp_id]},
        )
        assert push_res.status_code == 200, push_res.text
        assert push_res.json()["sent_count"] == 1
        clay_req = clay_route.calls.last.request
        assert clay_req.headers["x-clay-webhook-auth"] == "super-secret-clay-hmac-key"
        assert clay_req.headers["x-clay-webhook-idempotency-key"] == f"ramain-{comp_id}"
        clay_body = json.loads(clay_req.content.decode())
        assert clay_body["domain"] == "meridianclaims.example.com"

        # 4. Clay inbound webhook rejects invalid signature (fail-closed)
        bad_cb = await client.post(
            f"/api/v1/webhooks/clay/{team_id}",
            json={"domain": "meridianclaims.example.com", "description": "Should fail"},
            headers={"X-Clay-Signature": "invalid"},
        )
        assert bad_cb.status_code == 401

        # 5. Clay inbound webhook accepts valid HMAC, fills missing fields without overwriting location, adds contact unverified
        cb_payload = {
            "domain": "meridianclaims.example.com",
            "description": "National claims administrator handling P&C workflows.",
            "employee_count": 480,
            "location": "New York, NY",  # Should NOT overwrite existing 'Austin, TX'
            "contacts": [
                {
                    "full_name": "Devon Brooks",
                    "job_title": "VP of Operations",
                    "email": "devon.brooks@meridianclaims.example.com",
                }
            ],
        }
        raw_cb = json.dumps(cb_payload).encode("utf-8")
        sig = hmac.new(b"super-secret-clay-hmac-key", raw_cb, hashlib.sha256).hexdigest()
        good_cb = await client.post(
            f"/api/v1/webhooks/clay/{team_id}",
            content=raw_cb,
            headers={"Content-Type": "application/json", "X-Clay-Signature": f"sha256={sig}"},
        )
        assert good_cb.status_code == 200, good_cb.text
        assert good_cb.json()["contacts_added"] == 1

        comp_after = (await client.get(f"/api/v1/companies/{comp_id}", headers=headers)).json()
        assert comp_after["description"] == "National claims administrator handling P&C workflows."
        assert comp_after["employee_count"] == 480
        assert comp_after["location"] == "Austin, TX"  # Preserved existing non-empty value

        contacts_after = (await client.get(f"/api/v1/contacts?company_id={comp_id}", headers=headers)).json()["items"]
        assert len(contacts_after) == 2
        clay_contact = next(c for c in contacts_after if c["full_name"] == "Devon Brooks")
        assert clay_contact["data_source"] == "clay"
        assert clay_contact["verification_status"] == "unverified"


@pytest.mark.asyncio
async def test_clay_missing_webhook_url():
    adapter = ClayAdapter(webhook_url="", webhook_secret="")
    t = await adapter.test_connection()
    assert t.ok is False
    assert t.details["manual_csv_supported"] is True
    push = await adapter.send_to_clay_webhook({"domain": "acme.com"})
    assert push.ok is False
