"""Abstract base adapter and shared HTTP retry logic for all external integrations."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import asyncio
import httpx


@dataclass
class AdapterResult:
    ok: bool
    message: str
    data: Any = None
    credits_consumed: int = 0
    unsupported: bool = False
    error_code: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)


class BaseIntegrationAdapter(ABC):
    """Unified interface for Apollo, Clay, HubSpot, n8n, and PostHog adapters."""

    provider_name: str = "base"

    @abstractmethod
    async def connect(self) -> AdapterResult:
        """Validate credentials and initialize connection."""

    @abstractmethod
    async def test_connection(self) -> AdapterResult:
        """Test connectivity and inspect permitted capabilities."""

    async def search_companies(self, query: Dict[str, Any]) -> AdapterResult:
        return AdapterResult(
            ok=False,
            unsupported=True,
            message=f"{self.provider_name} does not support company search via API.",
        )

    async def search_contacts(self, query: Dict[str, Any]) -> AdapterResult:
        return AdapterResult(
            ok=False,
            unsupported=True,
            message=f"{self.provider_name} does not support contact search via API.",
        )

    async def enrich_company(self, domain: str) -> AdapterResult:
        return AdapterResult(
            ok=False,
            unsupported=True,
            message=f"{self.provider_name} does not support automated company enrichment via API.",
        )

    async def sync_company(self, company_payload: Dict[str, Any]) -> AdapterResult:
        return AdapterResult(
            ok=False,
            unsupported=True,
            message=f"{self.provider_name} does not support CRM company sync.",
        )

    async def sync_contact(self, contact_payload: Dict[str, Any], external_company_id: Optional[str] = None) -> AdapterResult:
        return AdapterResult(
            ok=False,
            unsupported=True,
            message=f"{self.provider_name} does not support CRM contact sync.",
        )

    async def get_usage(self) -> AdapterResult:
        return AdapterResult(
            ok=True,
            message="Usage metrics not exposed by provider API.",
            data={"credits_tracked_locally": True},
        )

    async def handle_webhook(self, payload: Dict[str, Any], headers: Dict[str, str]) -> AdapterResult:
        return AdapterResult(
            ok=False,
            unsupported=True,
            message=f"{self.provider_name} webhook handling not implemented.",
        )

    async def _request_with_retry(
        self,
        method: str,
        url: str,
        *,
        headers: Optional[Dict[str, str]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        timeout: float = 15.0,
        max_retries: int = 2,
    ) -> httpx.Response:
        """Perform HTTP request with exponential backoff on 429/5xx or transport errors."""
        last_exc: Optional[Exception] = None
        async with httpx.AsyncClient(timeout=timeout) as client:
            for attempt in range(max_retries + 1):
                try:
                    resp = await client.request(
                        method=method,
                        url=url,
                        headers=headers,
                        json=json_body,
                        params=params,
                    )
                    if resp.status_code in {429, 500, 502, 503, 504} and attempt < max_retries:
                        delay = 0.5 * (2**attempt)
                        if resp.status_code == 429:
                            retry_after = resp.headers.get("retry-after")
                            if retry_after:
                                try:
                                    delay = min(max(float(retry_after), 0.1), 5.0)
                                except ValueError:
                                    pass
                        await asyncio.sleep(delay)
                        continue
                    return resp
                except httpx.HTTPError as exc:
                    last_exc = exc
                    if attempt < max_retries:
                        await asyncio.sleep(0.5 * (2**attempt))
                        continue
                    raise
        raise RuntimeError(f"Request failed after retries: {last_exc}")
