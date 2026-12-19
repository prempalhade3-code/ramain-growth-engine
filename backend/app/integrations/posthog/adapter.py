"""PostHog product analytics adapter (strictly PII-free event payloads)."""

from typing import Any, Dict, Optional

from app.core.config import get_settings
from app.integrations.base import AdapterResult, BaseIntegrationAdapter

FORBIDDEN_PII_KEYS = {"email", "full_name", "name", "email_body", "subject", "phone", "linkedin_intro"}


def sanitize_analytics_properties(props: Dict[str, Any]) -> Dict[str, Any]:
    """Strip any sensitive contact or outreach content fields before sending to PostHog."""
    return {k: v for k, v in props.items() if k.lower() not in FORBIDDEN_PII_KEYS}


class PostHogAdapter(BaseIntegrationAdapter):
    provider_name = "posthog"

    def __init__(self, api_key: Optional[str] = None, host: Optional[str] = None) -> None:
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.posthog_api_key
        self.host = (host if host is not None else settings.posthog_host).rstrip("/")

    async def connect(self) -> AdapterResult:
        return await self.test_connection()

    async def test_connection(self) -> AdapterResult:
        if not self.api_key:
            return AdapterResult(
                ok=False,
                message="PostHog API key not configured. Analytics remain stored internally in PostgreSQL.",
            )
        return AdapterResult(
            ok=True,
            message=f"PostHog configured ({self.host}). PII-free product telemetry active.",
        )

    async def track(self, distinct_id: str, event: str, properties: Optional[Dict[str, Any]] = None) -> AdapterResult:
        if not self.api_key:
            return AdapterResult(ok=False, message="PostHog not configured.")
        clean_props = sanitize_analytics_properties(properties or {})
        clean_props["$lib"] = "ramain-growth-engine-backend"
        try:
            resp = await self._request_with_retry(
                "POST",
                f"{self.host}/capture/",
                json_body={
                    "api_key": self.api_key,
                    "event": event,
                    "distinct_id": distinct_id,
                    "properties": clean_props,
                },
                timeout=5.0,
                max_retries=1,
            )
            if 200 <= resp.status_code < 300:
                return AdapterResult(ok=True, message=f"Tracked PostHog event '{event}'.")
            return AdapterResult(ok=False, error_code=str(resp.status_code), message="PostHog capture failed.")
        except Exception as exc:
            return AdapterResult(ok=False, message=f"PostHog capture error: {exc}")
