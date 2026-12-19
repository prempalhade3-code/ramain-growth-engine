"""Wikidata SPARQL & entity API adapter (free CC0 structured public data).

Capabilities:
- Discover US insurance companies (`P17 = Q30`, `P452 = Q43183` / `P31 = Q11618908`) with
  official websites (`P856`), US headquarters (`P159`), and employee counts (`P1128`).
- Safely verify official corporate websites (`P856`) for US regulatory records via
  `wbsearchentities` + `Special:EntityData` (rejects malformed URLs, disambiguation/human/surname
  entities, non-US entities, and unrelated businesses).
"""

import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from app.integrations.base import AdapterResult, BaseIntegrationAdapter

WIKIDATA_SPARQL_URL = "https://query.wikidata.org/sparql"
WIKIDATA_API_URL = "https://www.wikidata.org/w/api.php"
WIKIDATA_ENTITY_URL = "https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"

NON_US_HQ_TERMS = (
    "london", "madrid", "zurich", "munich", "paris", "tokyo", "toronto", "montreal",
    "bermuda", "hamilton", "taipei", "singapore", "dublin", "cologno", "berlin",
    "amsterdam", "hong kong", "sydney", "mumbai", "beijing", "seoul", "oslo",
)

BAD_ENTITY_DESC_TERMS = (
    "family name", "surname", "given name", "wikimedia disambiguation",
    "municipality", "town in", "city in", "village in", "river in", "software",
    "developer", "video game", "film", "album", "song",
)

INSURANCE_DESC_TERMS = (
    "insur", "underwrit", "reinsur", "claims", "broker", "casualty", "property",
    "third-party administrator", "managing general", "mutual", "indemnity", "surety",
    "workers' comp", "actuar", "risk management",
)

STOP_NAME_TOKENS = {
    "inc", "incorporated", "llc", "llp", "ltd", "corp", "corporation", "co", "company",
    "the", "of", "and", "services", "service", "group", "holdings", "holding", "usa",
    "us", "america", "american", "texas", "risk", "management", "agency", "insurance",
}


def validate_wikidata_website(raw_url: Optional[str]) -> Optional[str]:
    """Reject malformed concatenated URLs, social media, and non-HTTP schemes."""
    if not raw_url or not isinstance(raw_url, str):
        return None
    s = raw_url.strip()
    # Catch Wikidata data defects like "http://www.a.comhttps://www.a.com"
    if s.lower().count("http://") + s.lower().count("https://") != 1:
        return None
    if not s.startswith(("http://", "https://")):
        return None
    parsed = urlparse(s)
    host = (parsed.netloc or "").lower().strip()
    if not host or "." not in host:
        return None
    if any(bad in host for bad in ("linkedin.com", "facebook.com", "twitter.com", "x.com", "wikipedia.org", "wikidata.org")):
        return None
    clean_host = host.removeprefix("www.")
    if not re.match(r"^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$", clean_host):
        return None
    return f"https://{clean_host}"


def _core_tokens(name: str) -> set[str]:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", name.lower())
    return {tok for tok in cleaned.split() if len(tok) > 1 and tok not in STOP_NAME_TOKENS}


def infer_category_from_text(name: str, desc: str) -> tuple[str, str]:
    text = f"{name} {desc}".lower()
    if any(k in text for k in ("third-party administrator", "third party administrator", "tpa", "claims administrator")):
        return "tpa", "Third-Party Administrator"
    if any(k in text for k in ("claims management", "claims services", "loss adjusting", "adjuster")):
        return "claims_management", "Claims Management Organization"
    if any(k in text for k in ("managing general agent", "managing general agency", "mga", "program administrator")):
        return "mga", "Managing General Agent"
    if any(k in text for k in ("insurance broker", "brokerage", "risk advisory", "insurance agency", "insurance services")):
        return "insurance_brokerage", "Insurance Brokerage"
    if any(k in text for k in ("property and casualty", "property & casualty", "p&c", "casualty insurance", "auto insurance", "homeowners insurance", "workers' compensation", "commercial lines", "specialty insurance", "mutual insurance", "indemnity")):
        return "pc_carrier", "Property & Casualty Insurer"
    if any(k in text for k in ("insurance software", "insurtech platform", "core system", "software company", "saas", "health insurance", "managed care", "health care company", "life insurance", "ehealth", "dental insurance", "annuit", "pharmacy benefit")):
        return "other", "Non-target Insurance / Health / InsurTech"
    return "other", "Unclassified Insurance Entity (verify line)"


def _build_search_variants(company_name: str) -> List[str]:
    """Generate conservative deduplicated search variants for Wikidata entity lookup."""
    raw = re.sub(r"\s+", " ", (company_name or "").strip())
    if not raw:
        return []
    variants: List[str] = [raw]
    # Strip trailing legal entity suffixes (Inc, LLC, Corp, etc.)
    no_legal = re.sub(
        r",?\s*\b(incorporated|inc|llc|llp|lp|ltd|limited|plc|corporation|corp|company|co)\.?$",
        "",
        raw,
        flags=re.IGNORECASE,
    ).strip(" ,.-")
    if no_legal and no_legal.lower() not in {v.lower() for v in variants}:
        variants.append(no_legal)
    # Strip trailing common US insurance subsidiary/agency descriptors
    no_desc = re.sub(
        r",?\s*\b(risk management services|insurance agency|insurance services|general agency|claims administration|claims management|management services|insurance company|agency)\b.*$",
        "",
        no_legal or raw,
        flags=re.IGNORECASE,
    ).strip(" ,.-")
    if no_desc and len(no_desc) >= 3 and no_desc.lower() not in {v.lower() for v in variants}:
        variants.append(no_desc)
    return variants[:3]


class WikidataAdapter(BaseIntegrationAdapter):
    provider_name = "wikidata"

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
                WIKIDATA_API_URL,
                headers=self._headers(),
                params={"action": "wbsearchentities", "search": "Chubb", "language": "en", "limit": "1", "format": "json"},
            )
            if resp.status_code == 200:
                return AdapterResult(ok=True, message="Wikidata public API is reachable.")
            return AdapterResult(ok=False, error_code=str(resp.status_code), message=f"Wikidata returned HTTP {resp.status_code}")
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Wikidata connection failed: {exc}")

    async def search_companies(self, query: Dict[str, Any]) -> AdapterResult:
        limit = min(max(int(query.get("per_page", 40)), 1), 100)
        requested_cat = str(query.get("insurance_category") or "").strip().lower()

        sparql = f"""
        SELECT DISTINCT ?item ?itemLabel ?website ?hqLabel ?emp ?desc WHERE {{
          {{ ?item wdt:P31 wd:Q11618908 . }} UNION {{ ?item wdt:P452 wd:Q43183 . }} UNION {{ ?item wdt:P452 wd:Q1572539 . }}
          ?item wdt:P17 wd:Q30 ;
                wdt:P856 ?website .
          OPTIONAL {{ ?item wdt:P159 ?hq . }}
          OPTIONAL {{ ?item wdt:P1128 ?emp . }}
          OPTIONAL {{ ?item schema:description ?desc . FILTER(LANG(?desc) = "en") }}
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
        }} LIMIT {min(limit * 3, 200)}
        """
        try:
            resp = await self._request_with_retry(
                "GET",
                WIKIDATA_SPARQL_URL,
                headers={**self._headers(), "Accept": "application/sparql-results+json"},
                params={"query": sparql, "format": "json"},
                timeout=20.0,
            )
            if resp.status_code != 200:
                return AdapterResult(ok=False, error_code=str(resp.status_code), message=f"Wikidata SPARQL returned HTTP {resp.status_code}")

            bindings = (resp.json().get("results") or {}).get("bindings") or []
            seen_qids: set[str] = set()
            seen_domains: set[str] = set()
            results: List[Dict[str, Any]] = []

            for b in bindings:
                uri = (b.get("item") or {}).get("value") or ""
                qid = uri.rsplit("/", 1)[-1]
                name = ((b.get("itemLabel") or {}).get("value") or "").strip()
                raw_site = (b.get("website") or {}).get("value")
                website = validate_wikidata_website(raw_site)
                if not qid or not name or qid in seen_qids or not website or re.match(r"^Q\d+$", name):
                    continue
                domain = urlparse(website).netloc.removeprefix("www.")
                if domain in seen_domains:
                    continue

                hq = ((b.get("hqLabel") or {}).get("value") or "").strip()
                if hq and any(t in hq.lower() for t in NON_US_HQ_TERMS):
                    continue
                # Reject obvious foreign ccTLD sites even if parent has US tag
                if domain.endswith((".de", ".it", ".es", ".fr", ".uk", ".co.uk", ".ca", ".jp", ".au")):
                    continue

                desc = ((b.get("desc") or {}).get("value") or "").strip()
                if any(bad in desc.lower() for bad in BAD_ENTITY_DESC_TERMS):
                    # Keep software vendor out of requested target list OR flag honestly as other
                    if requested_cat and requested_cat != "other":
                        continue

                cat, biz_type = infer_category_from_text(name, desc)
                if requested_cat and requested_cat != "all" and cat != requested_cat:
                    continue

                emp_raw = (b.get("emp") or {}).get("value")
                emp_count: Optional[int] = None
                if emp_raw:
                    try:
                        emp_count = int(float(emp_raw))
                    except ValueError:
                        emp_count = None

                seen_qids.add(qid)
                seen_domains.add(domain)
                results.append(
                    {
                        "name": name,
                        "website": website,
                        "domain": domain,
                        "industry": "Insurance",
                        "sub_industry": biz_type,
                        "insurance_category": cat,
                        "business_type": biz_type,
                        "country": "United States",
                        "location": f"{hq}, US" if hq else "United States",
                        "us_presence": "verified_us",
                        "employee_count": emp_count,
                        "scale_indicator": f"{emp_count:,} employees (Wikidata)" if emp_count else None,
                        "external_id": f"WD:{qid}",
                        "discovery_source": "wikidata",
                        "discovery_source_url": uri,
                        "source_url": uri,
                        "discovery_evidence": f"Wikidata {qid} (country=US P17:Q30, official website P856): {desc or 'No description provided'}",
                        "description": desc or None,
                        "needs_website": False,
                    }
                )
                if len(results) >= limit:
                    break

            return AdapterResult(
                ok=True,
                message=f"Retrieved {len(results)} US insurance company record(s) with official websites from Wikidata (CC0).",
                data=results,
                details={"source": "wikidata_sparql"},
            )
        except Exception as exc:
            return AdapterResult(ok=False, message=f"Wikidata discovery failed: {exc}")

    async def resolve_official_website(self, company_name: str) -> Optional[Dict[str, Any]]:
        """Safely resolve a verified official US website (P856) + metadata from Wikidata using multiple name variants."""
        core_target = _core_tokens(company_name)
        if not core_target:
            return None
        variants = _build_search_variants(company_name)
        seen_qids: set[str] = set()
        try:
            for query_text in variants:
                s_resp = await self._request_with_retry(
                    "GET",
                    WIKIDATA_API_URL,
                    headers=self._headers(),
                    params={"action": "wbsearchentities", "search": query_text, "language": "en", "limit": "5", "format": "json"},
                    timeout=8.0,
                    max_retries=1,
                )
                if s_resp.status_code != 200:
                    continue
                hits = s_resp.json().get("search") or []
                for h in hits:
                    qid = h.get("id")
                    if not qid or qid in seen_qids:
                        continue
                    seen_qids.add(qid)
                    label = str(h.get("label") or "")
                    desc = str(h.get("description") or "")
                    desc_low = desc.lower()
                    if any(b in desc_low for b in BAD_ENTITY_DESC_TERMS):
                        continue
                    if not any(t in desc_low for t in INSURANCE_DESC_TERMS):
                        continue
                    core_hit = _core_tokens(label)
                    if not core_hit:
                        continue
                    overlap = len(core_target & core_hit) / max(1, min(len(core_target), len(core_hit)))
                    if overlap < 0.7:
                        continue

                    e_resp = await self._request_with_retry(
                        "GET",
                        WIKIDATA_ENTITY_URL.format(qid=qid),
                        headers=self._headers(),
                        timeout=8.0,
                        max_retries=1,
                    )
                    if e_resp.status_code != 200:
                        continue
                    ent = (e_resp.json().get("entities") or {}).get(qid) or {}
                    claims = ent.get("claims") or {}
                    p17 = [
                        c.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id")
                        for c in claims.get("P17", [])
                    ]
                    if "Q30" not in p17:
                        continue
                    p856 = claims.get("P856", [])
                    raw_site = p856[0].get("mainsnak", {}).get("datavalue", {}).get("value") if p856 else None
                    website = validate_wikidata_website(raw_site)
                    if not website:
                        continue
                    emp_claims = claims.get("P1128", [])
                    emp_count = None
                    if emp_claims:
                        amt = emp_claims[0].get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("amount")
                        if amt:
                            try:
                                emp_count = int(float(str(amt).lstrip("+")))
                            except ValueError:
                                emp_count = None
                    return {
                        "qid": qid,
                        "website": website,
                        "domain": urlparse(website).netloc.removeprefix("www."),
                        "description": desc,
                        "employee_count": emp_count,
                        "wikidata_url": f"https://www.wikidata.org/wiki/{qid}",
                        "confidence": "high" if overlap >= 0.9 else "medium",
                        "matched_query": query_text,
                        "name_overlap": round(overlap, 2),
                    }
        except Exception:
            return None
        return None
