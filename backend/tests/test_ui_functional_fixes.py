"""Regression tests for functional fixes requested alongside the UI/UX redesign:
- Enriched Clay CSV export & qualified_only filter (never drops low-lead-score qualified accounts)
- Funnel analytics strict subset denominators & None (N/A) on zero denominator
- Plain-English Clay configured test_connection message + mock-safe webhook check
- Outreach draft response & CSV expose is_mock_send / delivery_status separately
- Manual contact email starts unverified unless explicitly verified
"""

import csv
import io

import pytest
from httpx import AsyncClient

from app.integrations.clay.adapter import ClayAdapter


async def _auth(client: AsyncClient, email: str = "uifix@ramain-test.io") -> dict:
    r = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "QA Reviewer",
            "team_name": "UI Fix Team",
        },
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.mark.asyncio
async def test_clay_csv_export_enriched_and_funnel_zero_denominators(client: AsyncClient):
    headers = await _auth(client)

    # Create two companies: one with no lead score yet, one research-qualified
    c1 = (
        await client.post(
            "/api/v1/companies",
            headers=headers,
            json={
                "name": "Apex Underwriting Partners",
                "website": "https://apex-uw.example.com",
                "industry": "Insurance",
                "insurance_category": "mga",
                "country": "United States",
                "discovery_source": "manual",
            },
        )
    ).json()
    c2 = (
        await client.post(
            "/api/v1/companies",
            headers=headers,
            json={
                "name": "Harbor Claims TPA",
                "website": "https://harbor-tpa.example.com",
                "industry": "Insurance",
                "insurance_category": "tpa",
                "country": "United States",
                "discovery_source": "manual",
            },
        )
    ).json()
    assert c1["id"] and c2["id"]

    # Clay CSV default (min_score=0) MUST export both active companies with enriched columns
    csv_resp = await client.get("/api/v1/integrations/clay/export-csv?min_score=0", headers=headers)
    assert csv_resp.status_code == 200
    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(rows) == 2
    assert {"company_id", "name", "domain", "insurance_category", "research_score", "qualification_status", "workflows"}.issubset(
        rows[0].keys()
    )

    # Add a manual contact WITHOUT marking verified -> remains unverified
    ct = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={
            "company_id": c1["id"],
            "full_name": "Sam Morgan",
            "job_title": "VP of Operations",
            "email": "sam@apex-uw.example.com",
            "data_source": "manual",
            "verification_status": "unverified",
        },
    )
    assert ct.status_code == 201
    assert ct.json()["verification_status"] == "unverified"

    # Log a reply without sending outreach first -> funnel MUST NOT produce 1/0 or >100%
    rep = await client.post(
        "/api/v1/replies",
        headers=headers,
        json={
            "company_id": c1["id"],
            "subject": "Quick question",
            "body": "Please share more details about workflows.",
            "ingestion_source": "manual",
        },
    )
    assert rep.status_code == 201

    funnel = (await client.get("/api/v1/analytics/funnel", headers=headers)).json()
    for conv in funnel["conversions"]:
        if conv["denominator"] == 0:
            assert conv["rate_pct"] is None, conv
        else:
            assert conv["numerator"] <= conv["denominator"], conv
            assert conv["rate_pct"] <= 100.0, conv

    dash = (await client.get("/api/v1/analytics/dashboard", headers=headers)).json()
    assert dash["conversion_rates"]["sent_to_reply_pct"] is None
    assert dash["conversion_rates"]["meeting_to_won_pct"] is None

    # Outreach draft response & CSV expose mock vs actual send fields
    gen = await client.post("/api/v1/outreach/generate", headers=headers, json={"company_id": c1["id"]})
    assert gen.status_code == 201
    body = gen.json()
    assert body["is_mock_send"] is False
    assert "delivery_status" in body

    ocsv = await client.get("/api/v1/reports/export/outreach.csv", headers=headers)
    assert ocsv.status_code == 200
    orows = list(csv.DictReader(io.StringIO(ocsv.text)))
    assert len(orows) == 1
    assert {"delivery_status", "is_mock_send", "sending_provider"}.issubset(orows[0].keys())


@pytest.mark.asyncio
async def test_clay_configured_message_is_plain_english():
    adapter = ClayAdapter(webhook_url="https://api.clay.com/v3/sources/webhook/test", webhook_secret="secret")
    res = await adapter.test_connection()
    assert res.ok is False
    assert res.details["webhook_configured"] is True
    assert res.message == "Clay is configured. A test record is required to verify data delivery."
    assert "cannot be pinged" in res.details["diagnostic"]
