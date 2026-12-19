"""Apollo.io official REST API adapter (2025/2026 endpoints, credit-guarded).

Uses official Apollo REST endpoints:
- GET  /api/v1/auth/health
- POST /api/v1/mixed_companies/search    (0 credits - discovery preview)
- POST /api/v1/mixed_people/api_search   (0 credits - replaces deprecated mixed_people/search; returns obfuscated last names & IDs)
- POST /api/v1/people/bulk_match         (credit-consuming - selective contact reveal)
- GET  /api/v1/organizations/enrich      (credit-consuming - selective org enrichment)
"""

from typing import Any, Dict, List, Optional

from app.core.config import get_settings
from app.integrations.base import AdapterResult, BaseIntegrationAdapter

APOLLO_BASE_URL = "https://api.apollo.io/api/v1"

SIZE_BAND_MAP: Dict[str, str] = {
    "1-50": "1,50",
    "51-200": "51,200",
    "201-500": "201,500",
    "501-1000": "501,1000",
    "1001-5000": "1001,5000",
    "1001+": "1001,100000",
    "5000+": "5001,100000",
}


def _extract_rate_limits(headers: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key in (
        "x-rate-limit-limit",
        "x-rate-limit-minute",
        "x-rate-limit-remaining",
        "x-minute-usage",
        "x-hourly-usage",
        "retry-after",
    ):
        val = headers.get(key) if headers is not None else None
        if val is not None:
            out[key] = val
    return out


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
                body = resp.json()
                is_logged_in = body.get("is_logged_in", True)
                if not is_logged_in:
                    return AdapterResult(
                        ok=False,
                        error_code="401",
                        message="Apollo API key responded but is not authenticated (is_logged_in=false).",
                    )
                return AdapterResult(
                    ok=True,
                    message="Connected to Apollo API.",
                    data=body,
                    details={"rate_limits": _extract_rate_limits(resp.headers)},
                )
            if resp.status_code in {401, 403}:
                return AdapterResult(
                    ok=False,
                    error_code=str(resp.status_code),
                    message="Apollo rejected the API key or your current Apollo plan restricts API access.",
                    details={"blocked": True, "rate_limits": _extract_rate_limits(resp.headers)},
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

        per_page = min(max(int(query.get("per_page", 25)), 1), 100)
        page = max(int(query.get("page", 1)), 1)
        payload: Dict[str, Any] = {
            "page": page,
            "per_page": per_page,
        }
        keywords = list(query.get("keywords") or [])
        for extra in (query.get("business_categories") or []):
            if str(extra).strip() and str(extra).lower() not in {k.lower() for k in keywords}:
                keywords.append(str(extra).strip())
        if query.get("industry"):
            # Include industry term in keyword tags if not already present (tag IDs differ per Apollo taxonomy)
            ind_kw = str(query["industry"]).lower()
            if ind_kw not in {k.lower() for k in keywords}:
                keywords.append(query["industry"])
        if keywords:
            payload["q_organization_keyword_tags"] = keywords
        if query.get("country"):
            payload["organization_locations"] = [query["country"]]
        if query.get("domain"):
            clean_dom = (
                str(query["domain"])
                .strip()
                .lower()
                .removeprefix("https://")
                .removeprefix("http://")
                .removeprefix("www.")
                .split("/")[0]
            )
            if clean_dom:
                payload["q_organization_domains"] = clean_dom
        if query.get("employee_range"):
            raw_range = str(query["employee_range"]).strip()
            if "," in raw_range:
                payload["organization_num_employees_ranges"] = [raw_range]
            elif raw_range in SIZE_BAND_MAP:
                payload["organization_num_employees_ranges"] = [SIZE_BAND_MAP[raw_range]]
        elif query.get("size_band") and query["size_band"] in SIZE_BAND_MAP:
            payload["organization_num_employees_ranges"] = [SIZE_BAND_MAP[query["size_band"]]]
        if query.get("organization_name"):
            payload["q_organization_name"] = query["organization_name"]

        try:
            resp = await self._request_with_retry(
                "POST",
                f"{APOLLO_BASE_URL}/mixed_companies/search",
                headers=self._headers(),
                json_body=payload,
            )
            rate_limits = _extract_rate_limits(resp.headers)
            if resp.status_code in {401, 402, 403}:
                return AdapterResult(
                    ok=False,
                    unsupported=resp.status_code in {402, 403},
                    error_code=str(resp.status_code),
                    message="Your Apollo plan or key does not permit mixed_companies/search via API. Use SEC EDGAR or CSV export instead.",
                    details={"blocked": True, "rate_limits": rate_limits},
                )
            if resp.status_code == 429:
                return AdapterResult(
                    ok=False,
                    error_code="429",
                    message="Apollo rate limit exceeded. Wait before retrying.",
                    details={"rate_limits": rate_limits},
                )
            if resp.status_code != 200:
                return AdapterResult(
                    ok=False,
                    error_code=str(resp.status_code),
                    message=f"Apollo company search error (HTTP {resp.status_code}).",
                    details={"rate_limits": rate_limits},
                )

            body = resp.json()
            orgs = body.get("organizations") or body.get("accounts") or []
            pagination = body.get("pagination") or {}
            normalized = []
            for org in orgs:
                domain = org.get("primary_domain") or org.get("website_url")
                if not domain:
                    continue
                normalized.append(
                    {
                        "name": org.get("name") or domain,
                        "website": org.get("website_url") or f"https://{domain}",
                        "domain": str(domain).lower().removeprefix("https://").removeprefix("http://").removeprefix("www.").split("/")[0],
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
                message=f"Retrieved {len(normalized)} companies from Apollo (0-credit discovery search).",
                data=normalized,
                credits_consumed=0,
                details={
                    "page": pagination.get("page", page),
                    "per_page": pagination.get("per_page", per_page),
                    "total_entries": pagination.get("total_entries", len(normalized)),
                    "total_pages": pagination.get("total_pages", 1),
                    "rate_limits": rate_limits,
                },
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Apollo company search failed: {exc}")

    async def search_contacts(self, query: Dict[str, Any]) -> AdapterResult:
        """Uses Apollo's current 0-credit mixed_people/api_search endpoint (replaces deprecated mixed_people/search)."""
        if not self.api_key:
            return AdapterResult(ok=False, message="Apollo API key is missing.")

        payload: Dict[str, Any] = {
            "page": max(int(query.get("page", 1)), 1),
            "per_page": min(max(int(query.get("per_page", 10)), 1), 100),
        }
        if query.get("domain"):
            clean_dom = (
                str(query["domain"])
                .strip()
                .lower()
                .removeprefix("https://")
                .removeprefix("http://")
                .removeprefix("www.")
                .split("/")[0]
            )
            if clean_dom:
                payload["q_organization_domains"] = clean_dom
        if query.get("organization_name"):
            payload["q_organization_name"] = str(query["organization_name"]).strip()
        if query.get("titles"):
            payload["person_titles"] = list(query["titles"])
        if query.get("seniorities"):
            payload["person_seniorities"] = list(query["seniorities"])
        if query.get("location"):
            payload["person_locations"] = [str(query["location"]).strip()]
        if query.get("department"):
            # Include department filter as keyword hint without fabricating Apollo internal taxonomy IDs
            payload["q_keywords"] = str(query["department"]).strip()

        try:
            resp = await self._request_with_retry(
                "POST",
                f"{APOLLO_BASE_URL}/mixed_people/api_search",
                headers=self._headers(),
                json_body=payload,
            )
            rate_limits = _extract_rate_limits(resp.headers)
            if resp.status_code in {401, 402, 403}:
                return AdapterResult(
                    ok=False,
                    unsupported=resp.status_code in {402, 403},
                    error_code=str(resp.status_code),
                    message="Apollo people search API is restricted on your current plan. Add contacts manually or via CSV.",
                    details={"blocked": True, "rate_limits": rate_limits},
                )
            if resp.status_code == 429:
                return AdapterResult(
                    ok=False,
                    error_code="429",
                    message="Apollo rate limit exceeded during people search. Wait before retrying.",
                    details={"rate_limits": rate_limits},
                )
            if resp.status_code != 200:
                return AdapterResult(
                    ok=False,
                    error_code=str(resp.status_code),
                    message=f"Apollo people search returned HTTP {resp.status_code}.",
                    details={"rate_limits": rate_limits},
                )

            body = resp.json()
            people = body.get("people") or []
            pagination = body.get("pagination") or {}
            contacts: List[Dict[str, Any]] = []
            for p in people:
                first_name = p.get("first_name") or ""
                last_name = p.get("last_name") or p.get("last_name_obfuscated") or ""
                name = p.get("name") or f"{first_name} {last_name}".strip()
                if not name:
                    continue
                email = p.get("email")
                # Never store placeholder/locked emails
                if email and "email_not_unlocked" in str(email):
                    email = None
                is_obfuscated = bool(p.get("last_name_obfuscated") and not p.get("last_name"))
                contacts.append(
                    {
                        "full_name": name,
                        "job_title": p.get("title") or "Executive",
                        "email": email,
                        "public_profile_url": p.get("linkedin_url"),
                        "apollo_person_id": p.get("id"),
                        # Never claim a contact is verified merely because Apollo returned it
                        "verification_status": "unverified",
                        "obfuscated": is_obfuscated,
                        "organization_name": (p.get("organization") or {}).get("name") if isinstance(p.get("organization"), dict) else None,
                    }
                )
            return AdapterResult(
                ok=True,
                message=f"Retrieved {len(contacts)} decision-makers from Apollo api_search (0 credits; contacts remain unverified until explicitly verified).",
                data=contacts,
                credits_consumed=0,
                details={
                    "page": pagination.get("page", payload["page"]),
                    "per_page": pagination.get("per_page", payload["per_page"]),
                    "total_entries": pagination.get("total_entries", len(contacts)),
                    "total_pages": pagination.get("total_pages", 1),
                    "rate_limits": rate_limits,
                },
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Apollo contact search failed: {exc}")

    async def enrich_people_bulk(self, person_ids: List[str]) -> AdapterResult:
        """Selectively reveal unmasked names & business emails via /people/bulk_match (consumes credits)."""
        if not self.api_key:
            return AdapterResult(ok=False, message="Apollo API key is missing.")
        clean_ids = [pid for pid in person_ids if pid][:10]
        if not clean_ids:
            return AdapterResult(ok=False, message="No valid Apollo person IDs provided.")
        try:
            resp = await self._request_with_retry(
                "POST",
                f"{APOLLO_BASE_URL}/people/bulk_match",
                headers=self._headers(),
                json_body={"details": [{"id": pid} for pid in clean_ids], "reveal_personal_emails": False},
            )
            rate_limits = _extract_rate_limits(resp.headers)
            if resp.status_code in {401, 402, 403}:
                return AdapterResult(
                    ok=False,
                    unsupported=resp.status_code in {402, 403},
                    error_code=str(resp.status_code),
                    message="Apollo bulk_match reveal requires sufficient credits or a higher API plan.",
                    details={"blocked": True, "rate_limits": rate_limits},
                )
            if resp.status_code != 200:
                return AdapterResult(
                    ok=False,
                    error_code=str(resp.status_code),
                    message=f"Apollo bulk_match returned HTTP {resp.status_code}.",
                    details={"rate_limits": rate_limits},
                )
            matches = resp.json().get("matches") or []
            return AdapterResult(
                ok=True,
                message=f"Revealed {len(matches)} contact(s) via Apollo bulk_match.",
                data=matches,
                credits_consumed=len(matches),
                details={"rate_limits": rate_limits},
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Apollo bulk_match failed: {exc}")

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
            if resp.status_code == 429:
                return AdapterResult(
                    ok=False,
                    error_code="429",
                    message="Apollo rate limit exceeded during organization enrichment. Wait before retrying.",
                    details={"rate_limits": _extract_rate_limits(resp.headers)},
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
