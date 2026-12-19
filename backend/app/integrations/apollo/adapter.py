"""Apollo.io official REST API adapter with credit guard and free-tier fallback."""

from typing import Any, Dict, List, Optional

from app.core.config import get_settings
from app.integrations.base import AdapterResult, BaseIntegrationAdapter

APOLLO_BASE_URL = "https://api.apollo.io/api/v1"


class ApolloAdapter(BaseIntegrationAdapter):
    provider_name = "apollo"

    def __init__(self, api_key: Optional[str] = None) -> None:
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.apollo_api_key

    def _headers(self) -> Dict[str, str]:
        return {
            "X-Api-Key": self.api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def connect(self) -> AdapterResult:
        return await self.test_connection()

    async def test_connection(self) -> AdapterResult:
        if not self.api_key:
            return AdapterResult(
                ok=False,
                message="Apollo API key is not configured. Add APOLLO_API_KEY in .env or use manual CSV/URL discovery.",
            )
        try:
            resp = await self._request_with_retry(
                "GET", f"{APOLLO_BASE_URL}/auth/health", headers=self._headers()
            )
            if resp.status_code == 200:
                return AdapterResult(
                    ok=True,
                    message="Connected to Apollo API.",
                    data=resp.json(),
                )
            if resp.status_code in {401, 403}:
                return AdapterResult(
                    ok=False,
                    error_code=str(resp.status_code),
                    message="Apollo rejected the API key or your current Apollo plan restricts API access.",
                )
            return AdapterResult(
                ok=False,
                error_code=str(resp.status_code),
                message=f"Apollo health check returned HTTP {resp.status_code}.",
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Apollo connection failed: {exc}")

    async def search_companies(self, query: Dict[str, Any]) -> AdapterResult:
        if not self.api_key:
            return AdapterResult(ok=False, message="Apollo API key is missing.")

        payload: Dict[str, Any] = {
            "page": query.get("page", 1),
            "per_page": min(int(query.get("per_page", 25)), 25),
        }
        if query.get("keywords"):
            payload["q_organization_keyword_tags"] = query["keywords"]
        if query.get("country"):
            payload["organization_locations"] = [query["country"]]

        try:
            resp = await self._request_with_retry(
                "POST",
                f"{APOLLO_BASE_URL}/mixed_companies/search",
                headers=self._headers(),
                json_body=payload,
            )
            if resp.status_code in {402, 403}:
                return AdapterResult(
                    ok=False,
                    unsupported=True,
                    error_code=str(resp.status_code),
                    message="Your Apollo plan does not permit mixed_companies/search via API. Use CSV export from Apollo UI instead.",
                )
            if resp.status_code != 200:
                return AdapterResult(
                    ok=False,
                    error_code=str(resp.status_code),
                    message=f"Apollo company search error (HTTP {resp.status_code}).",
                )

            body = resp.json()
            orgs = body.get("organizations") or body.get("accounts") or []
            normalized = []
            for org in orgs:
                domain = org.get("primary_domain") or org.get("website_url")
                if not domain:
                    continue
                normalized.append(
                    {
                        "name": org.get("name") or domain,
                        "website": org.get("website_url") or f"https://{domain}",
                        "industry": org.get("industry") or query.get("industry") or "Other",
                        "country": org.get("country") or query.get("country") or "United States",
                        "location": ", ".join(filter(None, [org.get("city"), org.get("state")])) or None,
                        "employee_count": org.get("estimated_num_employees"),
                        "apollo_org_id": org.get("id"),
                        "description": org.get("short_description"),
                    }
                )
            return AdapterResult(
                ok=True,
                message=f"Retrieved {len(normalized)} companies from Apollo.",
                data=normalized,
                credits_consumed=1,
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Apollo company search failed: {exc}")

    async def search_contacts(self, query: Dict[str, Any]) -> AdapterResult:
        if not self.api_key:
            return AdapterResult(ok=False, message="Apollo API key is missing.")

        payload: Dict[str, Any] = {
            "page": query.get("page", 1),
            "per_page": min(int(query.get("per_page", 10)), 25),
        }
        if query.get("domain"):
            payload["q_organization_domains"] = query["domain"]
        if query.get("titles"):
            payload["person_titles"] = query["titles"]

        try:
            resp = await self._request_with_retry(
                "POST",
                f"{APOLLO_BASE_URL}/mixed_people/search",
                headers=self._headers(),
                json_body=payload,
            )
            if resp.status_code in {402, 403}:
                return AdapterResult(
                    ok=False,
                    unsupported=True,
                    error_code=str(resp.status_code),
                    message="Apollo people search API is restricted on your current plan. Add contacts manually or via CSV.",
                )
            if resp.status_code != 200:
                return AdapterResult(
                    ok=False,
                    error_code=str(resp.status_code),
                    message=f"Apollo people search returned HTTP {resp.status_code}.",
                )

            people = resp.json().get("people") or []
            contacts: List[Dict[str, Any]] = []
            for p in people:
                name = p.get("name") or f"{p.get('first_name', '')} {p.get('last_name', '')}".strip()
                if not name:
                    continue
                email = p.get("email")
                # Never mark placeholder/locked emails as verified
                if email and "email_not_unlocked" in email:
                    email = None
                contacts.append(
                    {
                        "full_name": name,
                        "job_title": p.get("title") or "Executive",
                        "email": email,
                        "public_profile_url": p.get("linkedin_url"),
                        "apollo_person_id": p.get("id"),
                        "verification_status": "source_verified" if email else "unverified",
                    }
                )
            return AdapterResult(
                ok=True,
                message=f"Retrieved {len(contacts)} decision-makers from Apollo.",
                data=contacts,
                credits_consumed=1,
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Apollo contact search failed: {exc}")

    async def enrich_company(self, domain: str) -> AdapterResult:
        if not self.api_key:
            return AdapterResult(ok=False, message="Apollo API key is missing.")
        try:
            resp = await self._request_with_retry(
                "GET",
                f"{APOLLO_BASE_URL}/organizations/enrich",
                headers=self._headers(),
                params={"domain": domain},
            )
            if resp.status_code in {402, 403}:
                return AdapterResult(
                    ok=False,
                    unsupported=True,
                    error_code=str(resp.status_code),
                    message="Apollo organization enrichment requires a higher plan tier.",
                )
            if resp.status_code != 200:
                return AdapterResult(
                    ok=False,
                    error_code=str(resp.status_code),
                    message=f"Apollo enrichment returned HTTP {resp.status_code}.",
                )
            org = resp.json().get("organization") or {}
            return AdapterResult(
                ok=True,
                message="Enriched company via Apollo.",
                data=org,
                credits_consumed=1,
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Apollo enrichment failed: {exc}")
