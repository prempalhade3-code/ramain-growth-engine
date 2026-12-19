"""n8n Community Edition authenticated webhook adapter."""

import json
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from app.core.config import get_settings
from app.core.security import sign_webhook_payload
from app.integrations.base import AdapterResult, BaseIntegrationAdapter

N8N_LIFECYCLE_EVENTS = [
    "company_imported",
    "company_research_completed",
    "prospect_qualified",
    "decision_maker_identified",
    "lead_approved",
    "outreach_draft_generated",
    "outreach_sent_manual",
    "reply_received",
    "follow_up_due",
    "meeting_booked",
]


class N8NAdapter(BaseIntegrationAdapter):
    provider_name = "n8n"

    def __init__(self, webhook_base_url: Optional[str] = None, webhook_secret: Optional[str] = None) -> None:
        settings = get_settings()
        self.webhook_base_url = (
            webhook_base_url if webhook_base_url is not None else settings.n8n_webhook_base_url
        ).rstrip("/")
        self.webhook_secret = webhook_secret if webhook_secret is not None else settings.n8n_webhook_secret

    async def connect(self) -> AdapterResult:
        return await self.test_connection()

    async def test_connection(self) -> AdapterResult:
        if not self.webhook_base_url:
            return AdapterResult(
                ok=False,
                message="n8n webhook base URL not configured. Set N8N_WEBHOOK_BASE_URL to enable external automation workflows.",
            )
        parsed = urlparse(self.webhook_base_url)
        health_url = f"{parsed.scheme}://{parsed.netloc}/healthz"
        try:
            resp = await self._request_with_retry("GET", health_url, timeout=4.0, max_retries=0)
            if 200 <= resp.status_code < 400:
                return AdapterResult(
                    ok=True,
                    message=f"n8n instance is reachable ({health_url}).",
                    details={"supported_events": N8N_LIFECYCLE_EVENTS, "health_status": resp.status_code},
                )
            return AdapterResult(
                ok=False,
                error_code=str(resp.status_code),
                message=f"n8n health endpoint returned HTTP {resp.status_code}.",
            )
        except Exception as exc:
            return AdapterResult(
                ok=False,
                message=f"n8n instance unreachable at {health_url}: {exc}",
                details={"supported_events": N8N_LIFECYCLE_EVENTS},
            )

    async def dispatch_event(self, event_name: str, payload: Dict[str, Any]) -> AdapterResult:
        if not self.webhook_base_url:
            return AdapterResult(
                ok=False,
                message="n8n webhook base URL not configured; workflow run recorded as skipped.",
            )
        target_url = f"{self.webhook_base_url}/{event_name}"
        envelope = {"event": event_name, "data": payload}
        raw = json.dumps(envelope, default=str).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.webhook_secret and self.webhook_secret != "change-me-n8n-shared-secret":
            headers["X-RamAIn-Signature"] = sign_webhook_payload(raw, self.webhook_secret)
            headers["Authorization"] = f"Bearer {self.webhook_secret}"

        try:
            resp = await self._request_with_retry(
                "POST", target_url, headers=headers, json_body=envelope, timeout=4.0, max_retries=1
            )
            if 200 <= resp.status_code < 300:
                return AdapterResult(
                    ok=True,
                    message=f"Dispatched n8n event '{event_name}'.",
                    data={"status_code": resp.status_code},
                )
            return AdapterResult(
                ok=False,
                error_code=str(resp.status_code),
                message=f"n8n webhook returned HTTP {resp.status_code}.",
                data={"status_code": resp.status_code},
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"n8n webhook unreachable: {exc}")
