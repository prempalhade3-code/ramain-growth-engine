"""Official Texas Department of Insurance (TDI) Open Data Socrata API adapter.

Uses public US state regulatory datasets on https://data.texas.gov (zero API key, zero scraping):
- pa9u-9s9w: Licensed P&C Insurance Carriers with NAIC ID & annual Texas policy counts.
- avjc-7u2m: Active Carrier Appointments for agencies/brokerages (scale indicator).
- 3yqc-fcdt: Active licensed Managing General Agencies (MGAs), Adjuster & Public Adjuster entities.

All records are real regulatory filings. Corporate websites are NEVER invented;
they are left blank unless verified via an independent public API (e.g. Wikidata P856).
"""

import urllib.parse
from typing import Any, Dict, List, Optional

from app.integrations.base import AdapterResult, BaseIntegrationAdapter

TDI_CARRIERS_URL = "https://data.texas.gov/resource/pa9u-9s9w.json"
TDI_APPOINTMENTS_URL = "https://data.texas.gov/resource/avjc-7u2m.json"
TDI_AGENCIES_URL = "https://data.texas.gov/resource/3yqc-fcdt.json"

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN",
    "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH",
    "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT",
    "VT", "VA", "WA", "WV", "WI", "WY",
}

TPA_NAME_TERMS = (
    "ADMINISTRAT", "THIRD PARTY", "TPA", "MANAGEMENT SERVICES", "CLAIMS MANAGEMENT",
    "BENEFITS ADMIN", "RISK SERVICES", "CCMSI", "SEDGWICK", "GALLAGHER BASSETT",
    "BROADSPIRE", "CORVEL", "CANNON COCHRAN", "HELMSMAN", "ESIS",
)

CLAIMS_PRIORITY_TERMS = (
    "CLAIM", "ADJUST", "RECOVERY", "SUBROGATION", "AFNI", "CRAWFORD", "JOHNSTON",
    "CANNON COCHRAN", "SEDGWICK", "PILOT", "RYZE", "VERICLAIM", "ENGLE MARTIN",
)


def _fmt_location(city: Optional[str], state: Optional[str]) -> Optional[str]:
    c = " ".join(str(city or "").split()).strip().title()
    s = str(state or "").strip().upper()
    if c and s:
        return f"{c}, {s}"
    return s or c or None


def _is_us_state(state: Optional[str]) -> bool:
    return str(state or "").strip().upper() in US_STATES


class TexasTdiAdapter(BaseIntegrationAdapter):
    provider_name = "texas_tdi"

    def _headers(self) -> Dict[str, str]:
        return {
            "User-Agent": "RamAInGrowthEngine/1.0 (research@ramain.ai)",
            "Accept": "application/json",
        }

    async def connect(self) -> AdapterResult:
        return await self.test_connection()

    async def test_connection(self) -> AdapterResult:
        try:
            resp = await self._request_with_retry(
                "GET",
                TDI_CARRIERS_URL,
                headers=self._headers(),
                params={"$limit": "1"},
            )
            if resp.status_code == 200:
                return AdapterResult(ok=True, message="Texas TDI Socrata Open Data API is reachable.")
            return AdapterResult(
                ok=False,
                error_code=str(resp.status_code),
                message=f"Texas TDI API returned HTTP {resp.status_code}.",
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Texas TDI connection failed: {exc}")

    async def search_companies(self, query: Dict[str, Any]) -> AdapterResult:
        category = str(query.get("insurance_category") or "pc_carrier").strip().lower()
        per_page = min(max(int(query.get("per_page", 15)), 1), 50)
        page = max(int(query.get("page", 1)), 1)
        offset = (page - 1) * per_page

        try:
            if category == "pc_carrier":
                return await self._search_pc_carriers(per_page, offset, page)
            if category == "insurance_brokerage":
                min_appts = int(query.get("min_appointments", 50))
                return await self._search_brokerages(per_page, offset, page, min_appts)
            if category == "mga":
                return await self._search_mgas(per_page, offset, page)
            if category == "tpa":
                return await self._search_tpa_candidates(per_page, offset, page)
            if category == "claims_management":
                return await self._search_claims_management(per_page, offset, page)
            return AdapterResult(
                ok=False,
                error_code="invalid_category",
                message=f"Unsupported TX TDI category '{category}'. Use pc_carrier, mga, tpa, insurance_brokerage, or claims_management.",
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Texas TDI search failed: {exc}")

    async def _search_pc_carriers(self, limit: int, offset: int, page: int) -> AdapterResult:
        params = {
            "$select": "company_name,naic_id,year,type_cd,col2",
            "$where": "type_cd in('Homeowners','Automobile','Workers'' Compensation') AND col2 IS NOT NULL AND year >= '2024'",
            "$order": "year DESC",
            "$limit": str(limit * 4),
            "$offset": str(offset),
        }
        resp = await self._request_with_retry("GET", TDI_CARRIERS_URL, headers=self._headers(), params=params)
        if resp.status_code != 200:
            return AdapterResult(ok=False, error_code=str(resp.status_code), message=f"TX TDI carriers returned HTTP {resp.status_code}")

        rows = resp.json()
        # Sort client-side by numeric policy count so Socrata text/number typing never causes HTTP 400
        def _parse_policies(row: Dict[str, Any]) -> int:
            try:
                return int(float(str(row.get("col2") or 0).replace(",", "")))
            except ValueError:
                return 0
        rows = sorted((r for r in rows if _parse_policies(r) >= 1000), key=_parse_policies, reverse=True)
        seen_naic: set[str] = set()
        results: List[Dict[str, Any]] = []
        source_url = f"{TDI_CARRIERS_URL}?{urllib.parse.urlencode(params)}"
        for r in rows:
            naic = str(r.get("naic_id") or "").strip()
            name = " ".join(str(r.get("company_name") or "").split()).strip()
            if not name or not naic or naic in seen_naic:
                continue
            seen_naic.add(naic)
            policies = int(float(r.get("col2") or 0))
            line = str(r.get("type_cd") or "P&C")
            yr = str(r.get("year") or "")
            item_url = f"{TDI_CARRIERS_URL}?naic_id={naic}"
            results.append(
                {
                    "name": name.title() if name.isupper() else name,
                    "website": None,
                    "domain": None,
                    "industry": "Insurance",
                    "sub_industry": f"P&C Carrier ({line})",
                    "insurance_category": "pc_carrier",
                    "business_type": "Licensed P&C Insurance Carrier",
                    "country": "United States",
                    "location": "Licensed in Texas, US",
                    "us_presence": "verified_us",
                    "employee_count": None,
                    "scale_indicator": f"{policies:,} TX {line} policies ({yr})",
                    "external_id": f"NAIC:{naic}",
                    "discovery_source": "texas_tdi",
                    "discovery_source_url": item_url,
                    "source_url": item_url,
                    "discovery_evidence": f"TX TDI pa9u-9s9w NAIC {naic}: {policies:,} active {line} policies reported in {yr}. Query: {source_url[:180]}",
                    "description": f"Texas-licensed Property & Casualty insurer (NAIC {naic}) writing {line} ({policies:,} policies in {yr}).",
                    "needs_website": True,
                }
            )
            if len(results) >= limit:
                break

        return AdapterResult(
            ok=True,
            message=f"Retrieved {len(results)} P&C insurance carriers from Texas TDI Open Data (ranked by policy volume).",
            data=results,
            details={"page": page, "per_page": limit, "dataset": "pa9u-9s9w"},
        )

    async def _search_brokerages(self, limit: int, offset: int, page: int, min_appts: int) -> AdapterResult:
        params = {
            "$select": "agency_name,npn,city,state,count(*) as appt_count",
            "$where": "npn IS NOT NULL AND agency_name IS NOT NULL",
            "$group": "agency_name,npn,city,state",
            "$having": f"count(*) >= {max(1, min_appts)}",
            "$order": "appt_count DESC",
            "$limit": str(limit),
            "$offset": str(offset),
        }
        resp = await self._request_with_retry("GET", TDI_APPOINTMENTS_URL, headers=self._headers(), params=params)
        if resp.status_code != 200:
            return AdapterResult(ok=False, error_code=str(resp.status_code), message=f"TX TDI appointments returned HTTP {resp.status_code}")

        rows = resp.json()
        results: List[Dict[str, Any]] = []
        for r in rows:
            npn = str(r.get("npn") or "").strip()
            name = " ".join(str(r.get("agency_name") or "").split()).strip()
            state = str(r.get("state") or "").strip().upper()
            if not name or not npn or not _is_us_state(state):
                continue
            appt_count = int(r.get("appt_count") or 0)
            item_url = f"{TDI_APPOINTMENTS_URL}?npn={npn}"
            results.append(
                {
                    "name": name.title() if name.isupper() else name,
                    "website": None,
                    "domain": None,
                    "industry": "Insurance",
                    "sub_industry": "Multi-Carrier Insurance Brokerage",
                    "insurance_category": "insurance_brokerage",
                    "business_type": "Licensed Insurance Brokerage / Agency",
                    "country": "United States",
                    "location": _fmt_location(r.get("city"), state),
                    "us_presence": "verified_us",
                    "employee_count": None,
                    "scale_indicator": f"{appt_count} active TX carrier appointments",
                    "external_id": f"NPN:{npn}",
                    "discovery_source": "texas_tdi",
                    "discovery_source_url": item_url,
                    "source_url": item_url,
                    "discovery_evidence": f"TX TDI avjc-7u2m NPN {npn} ({_fmt_location(r.get('city'), state)}): {appt_count} active insurance carrier appointments.",
                    "description": f"Multi-carrier insurance brokerage licensed in Texas (NPN {npn}) with {appt_count} active carrier appointments.",
                    "needs_website": True,
                }
            )

        return AdapterResult(
            ok=True,
            message=f"Retrieved {len(results)} high-scale US insurance brokerages from Texas TDI (>={min_appts} carrier appointments).",
            data=results,
            details={"page": page, "per_page": limit, "dataset": "avjc-7u2m"},
        )

    async def _search_mgas(self, limit: int, offset: int, page: int) -> AdapterResult:
        params = {
            "$where": "license_type='Managing General Agency' AND agency_type IN('Corporation','Limited Liability Company','Partnership')",
            "$order": "license_issue_date ASC",
            "$limit": str(limit * 2),
            "$offset": str(offset),
        }
        resp = await self._request_with_retry("GET", TDI_AGENCIES_URL, headers=self._headers(), params=params)
        if resp.status_code != 200:
            return AdapterResult(ok=False, error_code=str(resp.status_code), message=f"TX TDI MGAs returned HTTP {resp.status_code}")

        rows = resp.json()
        seen_npn: set[str] = set()
        results: List[Dict[str, Any]] = []
        for r in rows:
            npn = str(r.get("npn") or "").strip()
            name = " ".join(str(r.get("org_name") or "").split()).strip()
            state = str(r.get("state") or "").strip().upper()
            if not name or not npn or npn in seen_npn or not _is_us_state(state):
                continue
            seen_npn.add(npn)
            lic = str(r.get("agency_license_number") or "")
            issue_yr = str(r.get("license_issue_date") or "")[:4]
            item_url = f"{TDI_AGENCIES_URL}?npn={npn}"
            results.append(
                {
                    "name": name.title() if name.isupper() else name,
                    "website": None,
                    "domain": None,
                    "industry": "Insurance",
                    "sub_industry": "Managing General Agent (MGA)",
                    "insurance_category": "mga",
                    "business_type": "Licensed Managing General Agency",
                    "country": "United States",
                    "location": _fmt_location(r.get("city"), state),
                    "us_presence": "verified_us",
                    "employee_count": None,
                    "scale_indicator": f"TX MGA licensed since {issue_yr}" if issue_yr else None,
                    "external_id": f"NPN:{npn}",
                    "discovery_source": "texas_tdi",
                    "discovery_source_url": item_url,
                    "source_url": item_url,
                    "discovery_evidence": f"TX TDI 3yqc-fcdt Managing General Agency License #{lic} (NPN {npn}), issued {issue_yr or 'N/A'}.",
                    "description": f"Texas-licensed Managing General Agency (NPN {npn}, License #{lic}) operating from {_fmt_location(r.get('city'), state)}.",
                    "needs_website": True,
                }
            )
            if len(results) >= limit:
                break

        return AdapterResult(
            ok=True,
            message=f"Retrieved {len(results)} active Managing General Agencies (MGAs) from Texas TDI Open Data.",
            data=results,
            details={"page": page, "per_page": limit, "dataset": "3yqc-fcdt"},
        )

    async def _search_tpa_candidates(self, limit: int, offset: int, page: int) -> AdapterResult:
        # TX TDI does not publish a standalone TPA Socrata table; query corporate Adjuster entities
        # whose legal names explicitly indicate third-party administration / claims management services.
        like_clauses = " OR ".join(f"upper(org_name) like '%{t}%'" for t in TPA_NAME_TERMS)
        params = {
            "$where": f"license_type IN('Adjuster','Managing General Agency','Risk Manager Agency') AND agency_type IN('Corporation','Limited Liability Company') AND ({like_clauses})",
            "$limit": str(limit * 2),
            "$offset": str(offset),
        }
        resp = await self._request_with_retry("GET", TDI_AGENCIES_URL, headers=self._headers(), params=params)
        if resp.status_code != 200:
            return AdapterResult(ok=False, error_code=str(resp.status_code), message=f"TX TDI TPA scan returned HTTP {resp.status_code}")

        rows = resp.json()
        seen_npn: set[str] = set()
        results: List[Dict[str, Any]] = []
        for r in rows:
            npn = str(r.get("npn") or "").strip()
            name = " ".join(str(r.get("org_name") or "").split()).strip()
            state = str(r.get("state") or "").strip().upper()
            lic_type = str(r.get("license_type") or "")
            if not name or not npn or npn in seen_npn or not _is_us_state(state):
                continue
            seen_npn.add(npn)
            lic = str(r.get("agency_license_number") or "")
            item_url = f"{TDI_AGENCIES_URL}?npn={npn}"
            # Note honestly that TX TDI tracks these under Adjuster/MGA/Risk Manager licenses rather than a dedicated TPA table
            results.append(
                {
                    "name": name.title() if name.isupper() else name,
                    "website": None,
                    "domain": None,
                    "industry": "Insurance",
                    "sub_industry": "Third-Party Administrator (TPA)",
                    "insurance_category": "tpa",
                    "business_type": f"TX TDI {lic_type} (TPA/Admin entity)",
                    "country": "United States",
                    "location": _fmt_location(r.get("city"), state),
                    "us_presence": "verified_us",
                    "employee_count": None,
                    "scale_indicator": None,
                    "external_id": f"NPN:{npn}",
                    "discovery_source": "texas_tdi",
                    "discovery_source_url": item_url,
                    "source_url": item_url,
                    "discovery_evidence": f"TX TDI 3yqc-fcdt {lic_type} License #{lic} (NPN {npn}) — name indicates claims/TPA administration.",
                    "description": f"Corporate {lic_type} entity licensed in Texas (NPN {npn}, {_fmt_location(r.get('city'), state)}) matching TPA/administration indicators.",
                    "needs_website": True,
                }
            )
            if len(results) >= limit:
                break

        return AdapterResult(
            ok=True,
            message=f"Retrieved {len(results)} TPA/administration candidates from Texas TDI Open Data (Adjuster/MGA/Risk Manager registry).",
            data=results,
            details={"page": page, "per_page": limit, "dataset": "3yqc-fcdt"},
        )

    async def _search_claims_management(self, limit: int, offset: int, page: int) -> AdapterResult:
        like_clauses = " OR ".join(f"upper(org_name) like '%{t}%'" for t in CLAIMS_PRIORITY_TERMS)
        params = {
            "$where": f"license_type IN('Adjuster','Public Insurance Adjuster') AND agency_type IN('Corporation','Limited Liability Company') AND ({like_clauses})",
            "$order": "license_issue_date ASC",
            "$limit": str(limit * 2),
            "$offset": str(offset),
        }
        resp = await self._request_with_retry("GET", TDI_AGENCIES_URL, headers=self._headers(), params=params)
        if resp.status_code != 200:
            return AdapterResult(ok=False, error_code=str(resp.status_code), message=f"TX TDI claims returned HTTP {resp.status_code}")

        rows = resp.json()
        seen_npn: set[str] = set()
        results: List[Dict[str, Any]] = []
        for r in rows:
            npn = str(r.get("npn") or "").strip()
            name = " ".join(str(r.get("org_name") or "").split()).strip()
            state = str(r.get("state") or "").strip().upper()
            lic_type = str(r.get("license_type") or "")
            if not name or not npn or npn in seen_npn or not _is_us_state(state):
                continue
            seen_npn.add(npn)
            lic = str(r.get("agency_license_number") or "")
            issue_yr = str(r.get("license_issue_date") or "")[:4]
            item_url = f"{TDI_AGENCIES_URL}?npn={npn}"
            results.append(
                {
                    "name": name.title() if name.isupper() else name,
                    "website": None,
                    "domain": None,
                    "industry": "Insurance",
                    "sub_industry": "Claims & Claims-Management",
                    "insurance_category": "claims_management",
                    "business_type": f"Licensed {lic_type} Firm",
                    "country": "United States",
                    "location": _fmt_location(r.get("city"), state),
                    "us_presence": "verified_us",
                    "employee_count": None,
                    "scale_indicator": f"TX {lic_type} licensed since {issue_yr}" if issue_yr else None,
                    "external_id": f"NPN:{npn}",
                    "discovery_source": "texas_tdi",
                    "discovery_source_url": item_url,
                    "source_url": item_url,
                    "discovery_evidence": f"TX TDI 3yqc-fcdt {lic_type} License #{lic} (NPN {npn}), issued {issue_yr or 'N/A'}.",
                    "description": f"Corporate {lic_type} organization licensed in Texas (NPN {npn}, {_fmt_location(r.get('city'), state)}).",
                    "needs_website": True,
                }
            )
            if len(results) >= limit:
                break

        return AdapterResult(
            ok=True,
            message=f"Retrieved {len(results)} corporate claims/adjuster firms from Texas TDI Open Data.",
            data=results,
            details={"page": page, "per_page": limit, "dataset": "3yqc-fcdt"},
        )
