"""SEC EDGAR public filings API adapter for free US company discovery.

Official public US Government API (no API key required):
- Requires a descriptive User-Agent header per SEC Fair Access policy.
- Respects <= 10 requests/second rate limit.
- Only returns factual filing metadata; NEVER fabricates company websites or domains.
"""

import asyncio
from typing import Any, Dict, List, Optional

from app.core.config import get_settings
from app.integrations.base import AdapterResult, BaseIntegrationAdapter

EFTS_SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik_padded}.json"

INDUSTRY_SIC_MAP: Dict[str, tuple[List[str], str]] = {
    "insurance": (["6411", "6331", "6311", "6321", "6399"], '"insurance"'),
    "pc_carrier": (["6331", "6399"], '"property and casualty" OR "fire, marine"'),
    "insurance_brokerage": (["6411"], '"insurance brokerage" OR "insurance services"'),
    "insurance brokerage": (["6411"], '"insurance brokerage"'),
    "mga": (["6411", "6331"], '"managing general agent" OR "program administrator"'),
    "tpa": (["6411", "6324", "8741"], '"third-party administrator" insurance'),
    "claims_management": (["6411", "6331", "8741"], '"claims management" OR "claims administration"'),
    "financial services": (["6162", "6163", "6199", "6282"], '"mortgage" OR "loan servicing"'),
    "mortgage": (["6162", "6163"], '"mortgage servicing" OR "loan origination"'),
    "pharma": (["2834", "2836", "5122"], '"pharmaceutical" operations'),
    "healthcare": (["8099", "8082", "6324", "8741"], '"revenue cycle" OR "healthcare administration"'),
    "logistics": (["4731", "4213", "4412"], '"freight" OR "logistics"'),
    "procurement": (["8742", "7389"], '"accounts payable" OR "procurement"'),
}

US_STATE_CODES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN",
    "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH",
    "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT",
    "VT", "VA", "WA", "WV", "WI", "WY",
}


def _is_us_biz_location(biz_loc: Optional[str]) -> bool:
    if not biz_loc or "," not in biz_loc:
        return False
    code = biz_loc.rsplit(",", 1)[-1].strip().upper()
    return code in US_STATE_CODES


def _clean_display_name(raw: str) -> str:
    # SEC display_names look like: "AON CORP  (AON)  (CIK 0000315293)"
    if "(" in raw:
        return " ".join(raw.split("(")[0].split()).strip()
    return " ".join(raw.split()).strip()


def _extract_domain(url: Optional[str]) -> Optional[str]:
    if not url or not str(url).strip():
        return None
    cleaned = str(url).strip().lower()
    for prefix in ("https://", "http://", "www."):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    domain = cleaned.split("/")[0].split("?")[0].strip()
    return domain if "." in domain else None


class SecEdgarAdapter(BaseIntegrationAdapter):
    provider_name = "sec_edgar"

    def __init__(self, user_agent: Optional[str] = None) -> None:
        settings = get_settings()
        self.user_agent = user_agent or settings.sec_edgar_user_agent

    def _headers(self) -> Dict[str, str]:
        return {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }

    async def connect(self) -> AdapterResult:
        return await self.test_connection()

    async def test_connection(self) -> AdapterResult:
        try:
            resp = await self._request_with_retry(
                "GET",
                EFTS_SEARCH_URL,
                headers=self._headers(),
                params={"q": '"insurance brokerage"', "forms": "10-K", "startdt": "2024-01-01", "size": "1"},
            )
            if resp.status_code == 200:
                return AdapterResult(ok=True, message="SEC EDGAR public filings API is reachable.")
            return AdapterResult(
                ok=False,
                error_code=str(resp.status_code),
                message=f"SEC EDGAR returned HTTP {resp.status_code}.",
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"SEC EDGAR connection failed: {exc}")

    async def search_companies(self, query: Dict[str, Any]) -> AdapterResult:
        requested_cat = str(query.get("insurance_category") or "").strip().lower()
        industry_raw = str(query.get("industry") or "Insurance").strip()
        lookup_key = requested_cat if requested_cat in INDUSTRY_SIC_MAP else industry_raw.lower()
        sics, default_q = INDUSTRY_SIC_MAP.get(lookup_key, ([], f'"{industry_raw}"'))
        for kw in (query.get("business_categories") or []):
            kw_low = str(kw).lower()
            if kw_low in INDUSTRY_SIC_MAP:
                sics = list(dict.fromkeys(sics + INDUSTRY_SIC_MAP[kw_low][0]))

        keywords = [str(k).strip() for k in (query.get("keywords") or []) if str(k).strip()]
        search_q = " ".join(f'"{k}"' for k in keywords) if keywords else default_q
        page = max(int(query.get("page", 1)), 1)
        per_page = min(max(int(query.get("per_page", 15)), 1), 25)
        offset = (page - 1) * per_page

        params: Dict[str, Any] = {
            "q": search_q,
            "forms": "10-K",
            "startdt": "2024-01-01",
            "from": str(offset),
            "size": str(min(per_page * 3, 60)),
        }

        try:
            resp = await self._request_with_retry(
                "GET",
                EFTS_SEARCH_URL,
                headers=self._headers(),
                params=params,
            )
            if resp.status_code != 200:
                return AdapterResult(
                    ok=False,
                    error_code=str(resp.status_code),
                    message=f"SEC EDGAR search returned HTTP {resp.status_code}.",
                )
            body = resp.json()
            hits = ((body.get("hits") or {}).get("hits")) or []
            total_obj = (body.get("hits") or {}).get("total") or {}
            total_hits = int(total_obj.get("value", len(hits))) if isinstance(total_obj, dict) else len(hits)

            seen_ciks: set[str] = set()
            candidates: List[Dict[str, Any]] = []
            for hit in hits:
                src = hit.get("_source") or {}
                ciks = src.get("ciks") or []
                if not ciks:
                    continue
                cik_raw = str(ciks[0]).zfill(10)
                if cik_raw in seen_ciks:
                    continue
                hit_sics = [str(s) for s in (src.get("sics") or [])]
                if sics and hit_sics and not any(s in sics for s in hit_sics):
                    continue
                seen_ciks.add(cik_raw)
                display_names = src.get("display_names") or []
                name = _clean_display_name(display_names[0]) if display_names else f"CIK {cik_raw}"
                biz_locs = src.get("biz_locations") or []
                biz_loc = biz_locs[0] if biz_locs else None
                # Enforce US-only filtering when country filter is United States (excludes Taipei/London foreign issuers)
                if str(query.get("country") or "United States").lower() in {"united states", "us", "usa"}:
                    if not _is_us_biz_location(biz_loc):
                        continue
                adsh = str(src.get("adsh") or "")
                cik_num = str(int(cik_raw))
                filing_url = (
                    f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{adsh.replace('-', '')}/{adsh}-index.htm"
                    if adsh
                    else f"https://www.sec.gov/edgar/browse/?CIK={cik_raw}"
                )
                candidates.append(
                    {
                        "cik": cik_raw,
                        "name": name,
                        "sic": hit_sics[0] if hit_sics else None,
                        "location": biz_loc,
                        "filing_date": src.get("file_date"),
                        "filing_url": filing_url,
                    }
                )
                if len(candidates) >= per_page:
                    break

            # Fetch submissions JSON (up to 15 politely throttled requests) for official metadata
            results: List[Dict[str, Any]] = []
            for idx, item in enumerate(candidates):
                website: Optional[str] = None
                domain: Optional[str] = None
                sic_desc: Optional[str] = None
                tickers: List[str] = []
                if idx < 15:
                    if idx > 0:
                        await asyncio.sleep(0.12)
                    try:
                        sub_resp = await self._request_with_retry(
                            "GET",
                            SUBMISSIONS_URL.format(cik_padded=item["cik"]),
                            headers=self._headers(),
                            timeout=10.0,
                            max_retries=1,
                        )
                        if sub_resp.status_code == 200:
                            sub = sub_resp.json()
                            raw_site = sub.get("website") or sub.get("investorWebsite") or ""
                            if isinstance(raw_site, str) and raw_site.strip():
                                cleaned = raw_site.strip()
                                if not cleaned.startswith(("http://", "https://")):
                                    cleaned = f"https://{cleaned}"
                                domain = _extract_domain(cleaned)
                                website = cleaned if domain else None
                            sic_desc = sub.get("sicDescription") or None
                            tickers = [str(t) for t in (sub.get("tickers") or []) if t]
                            if sub.get("name"):
                                item["name"] = str(sub["name"]).strip()
                    except Exception:
                        # Keep factual EFTS metadata without inventing website/domain
                        pass

                inferred_cat = (
                    requested_cat
                    if requested_cat in {"pc_carrier", "mga", "tpa", "insurance_brokerage", "claims_management"}
                    else ("pc_carrier" if item["sic"] in {"6331", "6399"} else ("insurance_brokerage" if item["sic"] == "6411" else "other"))
                )
                evidence_str = (
                    f"SEC EDGAR 10-K filer (CIK {item['cik']}"
                    + (f", Ticker: {', '.join(tickers)}" if tickers else "")
                    + (f", SIC {item['sic']}" if item["sic"] else "")
                    + (f" - {sic_desc}" if sic_desc else "")
                    + (f", latest 10-K: {item['filing_date']}" if item["filing_date"] else "")
                    + ")."
                )
                results.append(
                    {
                        "name": item["name"],
                        "website": website,
                        "domain": domain,
                        "industry": industry_raw,
                        "sub_industry": sic_desc,
                        "insurance_category": inferred_cat,
                        "business_type": f"US Public Filer (SIC {item['sic']})" if item["sic"] else "US Public Filer",
                        "country": "United States",
                        "location": item["location"],
                        "us_presence": "verified_us" if _is_us_biz_location(item["location"]) else "non_us",
                        "employee_count": None,
                        "scale_indicator": "SEC 10-K public reporting company",
                        "external_id": f"CIK:{item['cik']}",
                        "description": evidence_str,
                        "discovery_evidence": evidence_str,
                        "discovery_source_url": item["filing_url"],
                        "cik": item["cik"],
                        "sic": item["sic"],
                        "tickers": tickers,
                        "filing_url": item["filing_url"],
                        "discovery_source": "sec_edgar",
                        "needs_website": website is None,
                    }
                )

            return AdapterResult(
                ok=True,
                message=(
                    f"Retrieved {len(results)} US public company filer(s) from SEC EDGAR (free, 0 credits). "
                    "Note: SEC submissions rarely list corporate websites, so verify/enter the official URL before importing rows marked 'needs website'."
                ),
                data=results,
                credits_consumed=0,
                details={
                    "page": page,
                    "per_page": per_page,
                    "total_entries": total_hits,
                    "total_pages": max((total_hits + per_page - 1) // per_page, 1),
                },
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"SEC EDGAR search failed: {exc}")
