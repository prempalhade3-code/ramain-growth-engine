"""HubSpot CRM v3 API adapter with duplicate detection and property mapping."""

from typing import Any, Dict, Optional

from app.core.config import get_settings
from app.integrations.base import AdapterResult, BaseIntegrationAdapter

HUBSPOT_BASE_URL = "https://api.hubapi.com"


class HubSpotAdapter(BaseIntegrationAdapter):
    provider_name = "hubspot"

    def __init__(self, access_token: Optional[str] = None) -> None:
        settings = get_settings()
        self.access_token = access_token if access_token is not None else settings.hubspot_access_token

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def connect(self) -> AdapterResult:
        return await self.test_connection()

    async def test_connection(self) -> AdapterResult:
        if not self.access_token:
            return AdapterResult(
                ok=False,
                message="HubSpot access token not configured. Internal CRM pipeline remains fully functional.",
            )
        try:
            resp = await self._request_with_retry(
                "GET",
                f"{HUBSPOT_BASE_URL}/crm/v3/objects/companies",
                headers=self._headers(),
                params={"limit": 1},
            )
            if resp.status_code == 200:
                return AdapterResult(ok=True, message="Connected to HubSpot CRM v3 API.")
            return AdapterResult(
                ok=False,
                error_code=str(resp.status_code),
                message=f"HubSpot API returned HTTP {resp.status_code}. Check Private App scopes (crm.objects.companies/contacts/deals).",
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"HubSpot connection failed: {exc}")

    async def _find_company_by_domain(self, domain: str) -> Optional[str]:
        resp = await self._request_with_retry(
            "POST",
            f"{HUBSPOT_BASE_URL}/crm/v3/objects/companies/search",
            headers=self._headers(),
            json_body={
                "filterGroups": [
                    {
                        "filters": [
                            {"propertyName": "domain", "operator": "EQ", "value": domain}
                        ]
                    }
                ],
                "limit": 1,
            },
        )
        if resp.status_code == 200:
            results = resp.json().get("results") or []
            if results:
                return str(results[0]["id"])
        return None

    async def sync_company(self, company_payload: Dict[str, Any]) -> AdapterResult:
        if not self.access_token:
            return AdapterResult(ok=False, message="HubSpot access token not configured.")

        domain = company_payload.get("domain", "")
        props = {
            "name": company_payload.get("name"),
            "domain": domain,
            "website": company_payload.get("website"),
            "industry": company_payload.get("industry"),
            "country": company_payload.get("country"),
            "description": (company_payload.get("description") or "")[:1000],
        }
        props = {k: v for k, v in props.items() if v is not None}

        try:
            existing_id = company_payload.get("hubspot_company_id") or await self._find_company_by_domain(domain)
            if existing_id:
                resp = await self._request_with_retry(
                    "PATCH",
                    f"{HUBSPOT_BASE_URL}/crm/v3/objects/companies/{existing_id}",
                    headers=self._headers(),
                    json_body={"properties": props},
                )
            else:
                resp = await self._request_with_retry(
                    "POST",
                    f"{HUBSPOT_BASE_URL}/crm/v3/objects/companies",
                    headers=self._headers(),
                    json_body={"properties": props},
                )

            if resp.status_code in {200, 201}:
                hs_id = str(resp.json().get("id") or existing_id)
                return AdapterResult(
                    ok=True,
                    message="Synced company with HubSpot CRM.",
                    data={"hubspot_company_id": hs_id, "updated": bool(existing_id)},
                )
            return AdapterResult(
                ok=False,
                error_code=str(resp.status_code),
                message=f"HubSpot company sync failed (HTTP {resp.status_code}).",
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"HubSpot company sync error: {exc}")

    async def _find_contact_by_email(self, email: str) -> Optional[str]:
        resp = await self._request_with_retry(
            "POST",
            f"{HUBSPOT_BASE_URL}/crm/v3/objects/contacts/search",
            headers=self._headers(),
            json_body={
                "filterGroups": [
                    {
                        "filters": [
                            {"propertyName": "email", "operator": "EQ", "value": email}
                        ]
                    }
                ],
                "limit": 1,
            },
        )
        if resp.status_code == 200:
            results = resp.json().get("results") or []
            if results:
                return str(results[0]["id"])
        return None

    async def sync_contact(
        self,
        contact_payload: Dict[str, Any],
        external_company_id: Optional[str] = None,
    ) -> AdapterResult:
        if not self.access_token:
            return AdapterResult(ok=False, message="HubSpot access token not configured.")

        email = contact_payload.get("email")
        if not email:
            return AdapterResult(
                ok=False,
                message="Contact has no business email; skipping HubSpot contact creation to avoid duplicate unkeyed records.",
            )

        name_parts = (contact_payload.get("full_name") or "").split(" ", 1)
        props = {
            "email": email,
            "firstname": name_parts[0],
            "lastname": name_parts[1] if len(name_parts) > 1 else "",
            "jobtitle": contact_payload.get("job_title"),
        }
        props = {k: v for k, v in props.items() if v is not None}

        try:
            existing_id = contact_payload.get("hubspot_contact_id") or await self._find_contact_by_email(email)
            if existing_id:
                resp = await self._request_with_retry(
                    "PATCH",
                    f"{HUBSPOT_BASE_URL}/crm/v3/objects/contacts/{existing_id}",
                    headers=self._headers(),
                    json_body={"properties": props},
                )
            else:
                resp = await self._request_with_retry(
                    "POST",
                    f"{HUBSPOT_BASE_URL}/crm/v3/objects/contacts",
                    headers=self._headers(),
                    json_body={"properties": props},
                )
            if resp.status_code in {200, 201}:
                hs_contact_id = str(resp.json().get("id") or existing_id)
                return AdapterResult(
                    ok=True,
                    message="Synced contact with HubSpot CRM.",
                    data={"hubspot_contact_id": hs_contact_id},
                )
            return AdapterResult(
                ok=False,
                error_code=str(resp.status_code),
                message=f"HubSpot contact sync failed (HTTP {resp.status_code}).",
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"HubSpot contact sync error: {exc}")
