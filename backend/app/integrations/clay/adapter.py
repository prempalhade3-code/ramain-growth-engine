"""Clay integration adapter: official Monitor Webhook push, signed callbacks, and CSV workflow.

Aligned with official Clay docs:
- Outbound push to a Clay Monitor Webhook uses `x-clay-webhook-auth` and `x-clay-webhook-idempotency-key`.
- Inbound callbacks from Clay routines use HMAC-SHA256 in `X-Clay-Signature` (we also accept `X-RamAIn-Signature`).
- Clay does not provide a generic self-serve REST search API; CSV export/import is the free-tier alternative.
"""

import hmac
import json
from typing import Any, Dict, Optional

from app.core.config import get_settings
from app.core.security import verify_webhook_signature
from app.integrations.base import AdapterResult, BaseIntegrationAdapter


class ClayAdapter(BaseIntegrationAdapter):
    provider_name = "clay"

    def __init__(self, webhook_url: Optional[str] = None, webhook_secret: Optional[str] = None) -> None:
        settings = get_settings()
        self.webhook_url = webhook_url if webhook_url is not None else settings.clay_webhook_url
        self.webhook_secret = webhook_secret if webhook_secret is not None else settings.clay_webhook_secret

    async def connect(self) -> AdapterResult:
        return await self.test_connection()

    async def test_connection(self) -> AdapterResult:
        if not self.webhook_url:
            return AdapterResult(
                ok=False,
                message="Clay is not connected. Add a webhook URL or use CSV export and import.",
                details={"manual_csv_supported": True, "webhook_verified": False},
            )
        return AdapterResult(
            ok=False,
            message="Clay is configured. A test record is required to verify data delivery.",
            details={
                "webhook_configured": True,
                "webhook_verified": False,
                "manual_csv_supported": True,
                "diagnostic": "Clay webhooks accept inbound row payloads only and cannot be pinged without creating a row.",
            },
        )

    async def enrich_company(self, domain: str) -> AdapterResult:
        return AdapterResult(
            ok=False,
            unsupported=True,
            message="Clay enrichment runs asynchronously via Monitor Webhooks or CSV export/import rather than synchronous REST.",
        )

    async def send_to_clay_webhook(
        self,
        payload: Dict[str, Any],
        idempotency_key: Optional[str] = None,
    ) -> AdapterResult:
        if not self.webhook_url:
            return AdapterResult(
                ok=False,
                message="Clay webhook URL is not configured. Export qualified leads as CSV and upload to Clay instead.",
            )
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.webhook_secret:
            # Official Clay Monitor Webhook auth header
            headers["x-clay-webhook-auth"] = self.webhook_secret
        if idempotency_key:
            headers["x-clay-webhook-idempotency-key"] = str(idempotency_key)[:250]

        try:
            resp = await self._request_with_retry("POST", self.webhook_url, headers=headers, json_body=payload)
            if 200 <= resp.status_code < 300:
                return AdapterResult(
                    ok=True,
                    message="Sent prospect payload to Clay Monitor Webhook.",
                    data={"status_code": resp.status_code},
                )
            return AdapterResult(
                ok=False,
                error_code=str(resp.status_code),
                message=f"Clay webhook returned HTTP {resp.status_code}.",
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Clay webhook dispatch failed: {exc}")

    def verify_inbound_request(self, raw_body: bytes, headers: Dict[str, str]) -> bool:
        """Fail-closed verification supporting X-Clay-Signature, X-RamAIn-Signature, or x-clay-webhook-auth."""
        if not self.webhook_secret:
            return False
        lower_headers = {k.lower(): v for k, v in headers.items()}
        clay_sig = lower_headers.get("x-clay-signature", "")
        if clay_sig and verify_webhook_signature(raw_body, clay_sig, self.webhook_secret):
            return True
        ramain_sig = lower_headers.get("x-ramain-signature", "")
        if ramain_sig and verify_webhook_signature(raw_body, ramain_sig, self.webhook_secret):
            return True
        auth_token = lower_headers.get("x-clay-webhook-auth", "")
        if auth_token and hmac.compare_digest(auth_token, self.webhook_secret):
            return True
        return False

    async def handle_webhook(self, payload: Dict[str, Any], headers: Dict[str, str]) -> AdapterResult:
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        if not self.verify_inbound_request(raw, headers):
            return AdapterResult(ok=False, error_code="401", message="Missing or invalid Clay webhook authentication.")
        if not payload.get("domain") and not payload.get("company_domain"):
            return AdapterResult(ok=False, error_code="400", message="Clay webhook payload missing 'domain' field.")
        return AdapterResult(ok=True, message="Accepted Clay enrichment callback.", data=payload)
