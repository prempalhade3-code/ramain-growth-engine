"""Pluggable multi-source web search provider abstraction (Brave Search & Google CSE).

Never hardcodes API keys, never consumes paid credits when unconfigured, and always
returns honest provider status when no search API key is present.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from app.core.config import get_settings

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "gclid", "fbclid", "msclkid", "mc_cid", "mc_eid", "ref",
}

BRAVE_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"
GOOGLE_CSE_URL = "https://www.googleapis.com/customsearch/v1"


@dataclass
class SearchResult:
    """Normalized search result across any web search provider."""

    query: str
    title: str
    url: str
    snippet: str
    domain: str
    provider: str
    category: str = "other"
    published_at: Optional[str] = None
    relevance_score: float = 0.0
    raw_meta: Dict[str, Any] = field(default_factory=dict)


def canonicalize_url(raw_url: str) -> str:
    """Normalize URL for deduplication (strip fragments, tracking params, trailing slash)."""
    s = (raw_url or "").strip()
    if not s:
        return ""
    parsed = urlparse(s)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = re.sub(r"/{2,}", "/", parsed.path or "/").rstrip("/") or "/"
    filtered_q = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_PARAMS
    ]
    query = urlencode(sorted(filtered_q))
    return urlunparse((scheme, netloc, path, "", query, ""))


def extract_domain(raw_url: str) -> str:
    """Extract normalized registrable host without www. prefix."""
    host = (urlparse(raw_url or "").netloc or "").lower().strip()
    host = host.split(":")[0]
    return host.removeprefix("www.")


class BaseWebSearchProvider:
    """Abstract interface implemented by every pluggable search provider."""

    provider_name: str = "base"

    @property
    def is_configured(self) -> bool:
        return False

    async def search(
        self,
        query: str,
        *,
        count: int = 5,
        timeout: float = 10.0,
    ) -> List[SearchResult]:
        raise NotImplementedError


class BraveSearchProvider(BaseWebSearchProvider):
    """Brave Web Search API adapter (requires BRAVE_SEARCH_API_KEY)."""

    provider_name = "brave_search"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key.strip()

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    async def search(
        self,
        query: str,
        *,
        count: int = 5,
        timeout: float = 10.0,
    ) -> List[SearchResult]:
        if not self.is_configured:
            return []
        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": self._api_key,
        }
        params = {"q": query, "count": min(max(count, 1), 20)}
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(BRAVE_SEARCH_URL, headers=headers, params=params)
            resp.raise_for_status()
            payload = resp.json()
        raw_items = (payload.get("web") or {}).get("results") or []
        results: List[SearchResult] = []
        for item in raw_items:
            url = canonicalize_url(str(item.get("url") or ""))
            if not url or not url.startswith(("http://", "https://")):
                continue
            results.append(
                SearchResult(
                    query=query,
                    title=str(item.get("title") or "").strip(),
                    url=url,
                    snippet=str(item.get("description") or "").strip(),
                    domain=extract_domain(url),
                    provider=self.provider_name,
                    published_at=item.get("page_age") or item.get("age") or None,
                )
            )
        return results


class GoogleCSEProvider(BaseWebSearchProvider):
    """Google Programmable Search (CSE) API adapter (requires GOOGLE_CSE_API_KEY + GOOGLE_CSE_CX)."""

    provider_name = "google_cse"

    def __init__(self, api_key: str, cx: str) -> None:
        self._api_key = api_key.strip()
        self._cx = cx.strip()

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and self._cx)

    async def search(
        self,
        query: str,
        *,
        count: int = 5,
        timeout: float = 10.0,
    ) -> List[SearchResult]:
        if not self.is_configured:
            return []
        params = {
            "key": self._api_key,
            "cx": self._cx,
            "q": query,
            "num": min(max(count, 1), 10),
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(GOOGLE_CSE_URL, params=params)
            resp.raise_for_status()
            payload = resp.json()
        raw_items = payload.get("items") or []
        results: List[SearchResult] = []
        for item in raw_items:
            url = canonicalize_url(str(item.get("link") or ""))
            if not url or not url.startswith(("http://", "https://")):
                continue
            results.append(
                SearchResult(
                    query=query,
                    title=str(item.get("title") or "").strip(),
                    url=url,
                    snippet=str(item.get("snippet") or "").strip(),
                    domain=extract_domain(url),
                    provider=self.provider_name,
                    published_at=None,
                )
            )
        return results


def get_configured_search_providers() -> List[BaseWebSearchProvider]:
    """Return currently configured, enabled web search providers (empty list if none configured)."""
    settings = get_settings()
    if not settings.research_enable_web_search:
        return []
    providers: List[BaseWebSearchProvider] = []
    if settings.brave_search_api_key.strip():
        providers.append(BraveSearchProvider(settings.brave_search_api_key))
    if settings.google_cse_api_key.strip() and settings.google_cse_cx.strip():
        providers.append(GoogleCSEProvider(settings.google_cse_api_key, settings.google_cse_cx))
    return providers
