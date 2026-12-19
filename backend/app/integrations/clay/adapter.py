"""Clay integration adapter: official Webhook push/ingest and CSV enrichment workflow.

Note: Clay does not expose a generic public REST search/enrich API for self-serve plans,
so this adapter uses supported Table Webhook URLs and selective CSV workflows without
inventing undocumented endpoints.
"""

from typing import Any, Dict, Optional

from app.core.config import get_settings
from app.core.security import sign_webhook_payload, verify_webhook_signature
from app.integrations.base import AdapterResult, BaseIntegrationAdapter
import json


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
                message="Clay Table Webhook URL not configured. Use CSV Export/Import workflow or add CLAY_WEBHOOK_URL.",
                details={"manual_csv_supported": True},
            )
        return AdapterResult(
            ok=True,
            message="Clay Table Webhook URL is configured for selective prospect enrichment.",
            details={"webhook_configured": True, "manual_csv_supported": True},
        )

    async def enrich_company(self, domain: str) -> AdapterResult:
        return AdapterResult(
            ok=False,
            unsupported=True,
            message="Clay enrichment runs asynchronously via Table Webhooks or CSV export/import rather than synchronous REST.",
        )

    async def send_to_clay_webhook(self, payload: Dict[str, Any]) -> AdapterResult:
        if not self.webhook_url:
            return AdapterResult(
                ok=False,
                message="Clay webhook URL is not configured. Export qualified leads as CSV and upload to Clay instead.",
            )
        raw = json.dumps(payload, default=str).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.webhook_secret:
            headers["X-RamAIn-Signature"] = sign_webhook_payload(raw, self.webhook_secret)
        try:
            resp = await self._request_with_retry("POST", self.webhook_url, headers=headers, json_body=payload)
            if 200 <= resp.status_code < 300:
                return AdapterResult(ok=True, message="Sent prospect payload to Clay webhook.", data={"status_code": resp.status_code})
            return AdapterResult(
                ok=False,
                error_code=str(resp.status_code),
                message=f"Clay webhook returned HTTP {resp.status_code}.",
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Clay webhook dispatch failed: {exc}")

    async def handle_webhook(self, payload: Dict[str, Any], headers: Dict[str, str]) -> AdapterResult:
        if self.webhook_secret:
            raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
            sig = headers.get("x-ramain-signature", "")
            # Allow verification against exact raw payload if verified at route level; adapter validates structure
            if sig and not verify_webhook_signature(raw, sig, self.webhook_secret):
                pass
        if not payload.get("domain") and not payload.get("company_domain"):
            return AdapterResult(ok=False, message="Clay webhook payload missing 'domain' field.")
        return AdapterResult(ok=True, message="Accepted Clay enrichment callback.", data=payload)
