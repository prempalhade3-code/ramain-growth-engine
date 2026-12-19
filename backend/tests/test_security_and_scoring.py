"""Focused unit tests for PII sanitization, webhook HMAC signatures, and scoring rules."""

import pytest

from app.core.security import sign_webhook_payload, verify_webhook_signature
from app.integrations.posthog.adapter import sanitize_analytics_properties


def test_posthog_strips_pii_fields():
    raw = {
        "company_id": "123",
        "industry": "Insurance",
        "email": "secret@company.com",
        "full_name": "Jane Doe",
        "email_body": "Hi Jane...",
        "subject": "Quick note",
    }
    clean = sanitize_analytics_properties(raw)
    assert clean == {"company_id": "123", "industry": "Insurance"}


def test_webhook_hmac_verification():
    body = b'{"domain":"acmemga.com","employee_count":150}'
    secret = "super-secret-key"
    sig = sign_webhook_payload(body, secret)
    assert verify_webhook_signature(body, sig, secret) is True
    assert verify_webhook_signature(body, f"sha256={sig}", secret) is True
    assert verify_webhook_signature(body, "bad-signature", secret) is False


@pytest.mark.asyncio
async def test_scoring_config_must_sum_to_100(client):
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "cfg@ramain.ai", "password": "StrongPassword123!", "full_name": "Config Admin"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    bad = await client.put(
        "/api/v1/auth/scoring-config",
        headers=headers,
        json={
            "weight_repetitive_workflows": 50,
            "weight_multiple_systems": 20,
            "weight_operational_hiring": 15,
            "weight_industry_relevance": 15,
            "weight_workflow_volume": 10,
            "weight_decision_maker": 10,
            "high_priority_threshold": 75,
            "medium_priority_threshold": 50,
        },
    )
    assert bad.status_code == 400
    assert "100" in bad.json()["detail"]
