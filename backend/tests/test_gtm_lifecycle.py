"""End-to-end tests for the complete RamAIn GTM lifecycle (Steps 3-11)."""

import pytest
from httpx import AsyncClient

from app.services.contacts import score_contact_relevance
from app.services.job_postings import extract_responsibilities_from_text
from app.services.reply_intelligence import classify_reply


def test_job_duty_extraction_ignores_generic_filler():
    text = (
        "We are a fast-paced environment with excellent communication skills. "
        "Responsibilities include entering claims data into Guidewire ClaimCenter "
        "and reviewing loss runs across multiple carrier portals. "
        "Equal opportunity employer."
    )
    duties = extract_responsibilities_from_text(text)
    assert len(duties) >= 1
    assert all("equal opportunity" not in d["quoted_passage"].lower() for d in duties)
    assert any(d["evidence_level"] == "DIRECT" for d in duties)
    assert any("Guidewire" in (d["system_mentioned"] or "") for d in duties)


def test_contact_relevance_ranks_claims_director_above_ceo():
    from app.models.company import OperationalSignal

    sig = OperationalSignal(
        signal_category="claims_processing",
        workflow_name="Claims Data Entry",
        possible_problem="Manual claims entry across carrier portals",
        ramain_use_case="Claims portal automation",
    )
    dir_score, _ = score_contact_relevance("Director of Claims Operations", signals=[sig], verification_status="user_verified", email="ops@example.com")
    ceo_score, _ = score_contact_relevance("CEO", signals=[sig], verification_status="user_verified", email="ceo@example.com")
    assert dir_score > ceo_score


def test_reply_classifier_covers_key_classes():
    assert classify_reply("Re: Quick question", "Please unsubscribe me and remove me from your list.")["classification"] == "unsubscribe"
    assert classify_reply("Re: Claims ops", "Let's schedule a call next Tuesday to discuss.")["classification"] == "wants_meeting"
    assert classify_reply("Automatic reply", "I am out of office until Monday.")["classification"] == "out_of_office"
    assert classify_reply("Re: Pricing", "How much does this cost?")["classification"] == "requests_pricing"
    assert classify_reply("Re: Security", "Do you have SOC 2 compliance?")["classification"] == "technical_question"
    assert classify_reply("Re: Wrong contact", "Please reach out to our VP of Claims instead.")["classification"] == "referral"


@pytest.mark.asyncio
async def test_full_gtm_lifecycle_end_to_end(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "gtm_e2e_test@ramain.ai",
            "password": "StrongTestPassword123!",
            "full_name": "GTM Operator",
            "team_name": "RamAIn GTM Test Team",
        },
    )
    assert reg.status_code == 201, reg.text
    auth_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # 1. Create company
    c_resp = await client.post(
        "/api/v1/companies",
        headers=auth_headers,
        json={
            "name": "Apex Claims TPA LLC",
            "website": "https://apexclaimstpa-test.example.com",
            "industry": "Insurance",
            "insurance_category": "tpa",
            "location": "Dallas, TX",
        },
    )
    assert c_resp.status_code == 201, c_resp.text
    company_id = c_resp.json()["id"]

    # 2. Manual enrichment & domain verification
    enr = await client.patch(
        f"/api/v1/companies/{company_id}/enrich",
        headers=auth_headers,
        json={"domain_verification_status": "verified", "domain_source": "manual_operator", "parent_company": "Apex Holdings"},
    )
    assert enr.status_code == 200
    assert enr.json()["domain_verification_status"] == "verified"

    # 3. Ingest job posting -> extracts responsibilities, evidence & buying intent
    jp_resp = await client.post(
        "/api/v1/job-postings",
        headers=auth_headers,
        json={
            "company_id": company_id,
            "title": "Claims Operations Specialist",
            "department": "Claims Operations",
            "location": "Remote, US",
            "raw_description": (
                "You will process claims intake and FNOL tickets daily. "
                "Manually enter claims data into Guidewire ClaimCenter and Excel spreadsheets. "
                "Follow up for missing documents and update carrier portals."
            ),
        },
    )
    assert jp_resp.status_code == 201, jp_resp.text
    jp_data = jp_resp.json()
    assert jp_data["is_new"] is True
    assert len(jp_data["responsibilities"]) >= 2
    duty_id = jp_data["responsibilities"][0]["id"]

    # Duplicate job posting is deduplicated
    jp_dup = await client.post(
        "/api/v1/job-postings",
        headers=auth_headers,
        json={
            "company_id": company_id,
            "title": "Claims Operations Specialist",
            "department": "Claims Operations",
            "location": "Remote, US",
            "raw_description": (
                "You will process claims intake and FNOL tickets daily. "
                "Manually enter claims data into Guidewire ClaimCenter and Excel spreadsheets. "
                "Follow up for missing documents and update carrier portals."
            ),
        },
    )
    assert jp_dup.json()["is_new"] is False

    # Review responsibility
    rev_resp = await client.patch(
        f"/api/v1/job-postings/responsibilities/{duty_id}/review",
        headers=auth_headers,
        json={"review_status": "approved"},
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["review_status"] == "approved"

    # 4. Evaluate separate qualification & buying intent
    qual = await client.post(f"/api/v1/qualification/companies/{company_id}/evaluate", headers=auth_headers)
    assert qual.status_code == 200, qual.text
    q_data = qual.json()
    assert q_data["account_fit_score"] > 0
    assert q_data["buying_intent_score"] > 0
    assert q_data["priority_tier"] in {"tier_1", "tier_2", "tier_3"}

    # 5. Add decision-maker contact & verify
    ct_resp = await client.post(
        "/api/v1/contacts",
        headers=auth_headers,
        json={
            "company_id": company_id,
            "full_name": "Jordan Patel",
            "job_title": "Director of Claims Operations",
            "email": "jordan.patel@apexclaimstpa-test.example.com",
            "data_source": "manual",
            "verification_status": "user_verified",
        },
    )
    assert ct_resp.status_code == 201, ct_resp.text
    contact_id = ct_resp.json()["id"]

    score_resp = await client.post(f"/api/v1/contacts/{contact_id}/score", headers=auth_headers)
    assert score_resp.status_code == 200
    assert score_resp.json()["department"] == "Claims Operations"
    assert score_resp.json()["relevance_score"] >= 70

    # 6. Generate evidence-backed outreach draft
    d_resp = await client.post(
        "/api/v1/outreach/generate",
        headers=auth_headers,
        json={"company_id": company_id, "contact_id": contact_id},
    )
    assert d_resp.status_code == 201, d_resp.text
    draft_id = d_resp.json()["id"]

    # Send MUST fail before explicit human approval
    blocked_send = await client.post(
        f"/api/v1/outreach/drafts/{draft_id}/send",
        headers=auth_headers,
        json={"use_mock": True},
    )
    assert blocked_send.status_code == 400

    # Edit creates version snapshot
    edit_resp = await client.post(
        f"/api/v1/outreach/drafts/{draft_id}/edit-version",
        headers=auth_headers,
        json={"subject": "Updated subject for Apex Claims", "change_note": "Tightened hook"},
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["version_number"] == 2

    versions = await client.get(f"/api/v1/outreach/drafts/{draft_id}/versions", headers=auth_headers)
    assert versions.status_code == 200
    assert len(versions.json()) >= 2

    # Approve then mock-send
    appr = await client.post(f"/api/v1/outreach/drafts/{draft_id}/approve", headers=auth_headers)
    assert appr.status_code == 200

    sent = await client.post(
        f"/api/v1/outreach/drafts/{draft_id}/send",
        headers=auth_headers,
        json={"use_mock": True},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["is_mock_send"] is True
    assert sent.json()["message_id"].startswith("mock-msg-")

    # Duplicate send MUST be blocked
    dup_send = await client.post(
        f"/api/v1/outreach/drafts/{draft_id}/send",
        headers=auth_headers,
        json={"use_mock": True},
    )
    assert dup_send.status_code == 409

    # 7. Ingest reply -> classifies & cancels open follow-up task
    rep = await client.post(
        "/api/v1/replies",
        headers=auth_headers,
        json={
            "company_id": company_id,
            "contact_id": contact_id,
            "draft_id": draft_id,
            "sender_email": "jordan.patel@apexclaimstpa-test.example.com",
            "subject": "Re: Updated subject for Apex Claims",
            "body": "Sounds interesting — let's schedule a call next Thursday.",
            "message_id": "reply-test-001",
        },
    )
    assert rep.status_code == 201, rep.text
    assert rep.json()["classification"] == "wants_meeting"
    assert rep.json()["follow_ups_cancelled"] >= 1

    # Duplicate reply message_id deduplicated
    rep_dup = await client.post(
        "/api/v1/replies",
        headers=auth_headers,
        json={
            "company_id": company_id,
            "subject": "Re: Updated subject for Apex Claims",
            "body": "Duplicate",
            "message_id": "reply-test-001",
        },
    )
    assert rep_dup.json()["duplicate"] is True

    # 8. Schedule meeting
    mtg = await client.post(
        "/api/v1/meetings",
        headers=auth_headers,
        json={
            "company_id": company_id,
            "contact_id": contact_id,
            "title": "Claims Automation Discovery Call",
            "scheduled_at": "2026-12-23T15:00:00Z",
            "agenda": "Review FNOL & Guidewire portal workflow",
        },
    )
    assert mtg.status_code == 201, mtg.text
    mtg_id = mtg.json()["id"]

    mtg_upd = await client.patch(
        f"/api/v1/meetings/{mtg_id}",
        headers=auth_headers,
        json={"status": "completed", "outcome": "Strong fit for pilot", "next_steps": "Send scope doc"},
    )
    assert mtg_upd.status_code == 200
    assert mtg_upd.json()["status"] == "completed"

    # 9. Unified company timeline & funnel analytics
    tl = await client.get(f"/api/v1/companies/{company_id}/timeline", headers=auth_headers)
    assert tl.status_code == 200
    assert len(tl.json()["events"]) >= 5

    funnel = await client.get("/api/v1/analytics/funnel", headers=auth_headers)
    assert funnel.status_code == 200
    counts = funnel.json()["counts"]
    assert counts["total_companies"] >= 1
    assert counts["emails_sent"] >= 1
    assert counts["replies_received"] >= 1
    assert counts["meetings_booked"] >= 1

    # 10. Unsubscribe reply triggers suppression
    unsub = await client.post(
        "/api/v1/replies",
        headers=auth_headers,
        json={
            "company_id": company_id,
            "contact_id": contact_id,
            "sender_email": "jordan.patel@apexclaimstpa-test.example.com",
            "subject": "Stop",
            "body": "Please unsubscribe me immediately.",
            "message_id": "reply-unsub-001",
        },
    )
    assert unsub.status_code == 201
    assert unsub.json()["classification"] == "unsubscribe"

    sup_list = await client.get("/api/v1/suppression", headers=auth_headers)
    assert sup_list.status_code == 200
    assert any(s["email"] == "jordan.patel@apexclaimstpa-test.example.com" for s in sup_list.json())
