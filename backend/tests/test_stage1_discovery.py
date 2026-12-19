"""Automated tests for Stage 1 US Insurance Company Discovery."""

import httpx
import pytest
import respx
from httpx import AsyncClient

from app.integrations.sec_edgar.adapter import EFTS_SEARCH_URL, SUBMISSIONS_URL
from app.integrations.texas_tdi.adapter import TDI_AGENCIES_URL, TDI_APPOINTMENTS_URL, TDI_CARRIERS_URL
from app.integrations.wikidata.adapter import (
    WIKIDATA_API_URL,
    WIKIDATA_ENTITY_URL,
    WIKIDATA_SPARQL_URL,
    WikidataAdapter,
    validate_wikidata_website,
)
from app.services.discovery import classify_insurance_discovery, normalize_company_name_key


async def _auth(client: AsyncClient, email: str = "stage1@ramain-test.io") -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": "Discovery Ops", "team_name": "Stage1 Team"},
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_wikidata_url_validator_and_classification():
    # Rejects malformed concatenated Wikidata URL
    assert validate_wikidata_website("http://www.crawfordandcompany.comhttps://www.crawfordandcompany.com") is None
    assert validate_wikidata_website("https://www.linkedin.com/company/acme") is None
    assert validate_wikidata_website("https://www.sedgwick.com/") == "https://sedgwick.com"

    # Conservative legal name normalization
    assert normalize_company_name_key("ACRISURE, LLC") == normalize_company_name_key("Acrisure")
    assert normalize_company_name_key("ARTHUR J. GALLAGHER & CO.") == normalize_company_name_key("Arthur J. Gallagher")
    assert normalize_company_name_key("American Family Mutual") != normalize_company_name_key("American Modern")

    # Relevance classification (strictly separated from buying intent)
    cat, us, rel, _ = classify_insurance_discovery(
        name="Duck Creek Technologies",
        description="Insurance software SaaS core system vendor",
        country="United States",
    )
    assert rel == "not_relevant"

    cat2, us2, rel2, _ = classify_insurance_discovery(
        name="Willis Towers Watson PLC",
        country="United Kingdom",
    )
    assert us2 == "non_us" and rel2 == "not_relevant"

    cat3, us3, rel3, reason3 = classify_insurance_discovery(
        name="Corner Local Agency",
        insurance_category="insurance_brokerage",
        country="United States",
        discovery_source="manual",
    )
    assert cat3 == "insurance_brokerage" and rel3 == "needs_review"

    cat4, us4, rel4, reason4 = classify_insurance_discovery(
        name="Brotherhood Mutual Insurance Company",
        insurance_category="pc_carrier",
        country="United States",
        us_presence="verified_us",
        scale_indicator="1,085 TX Workers' Compensation policies (2025)",
        discovery_source="texas_tdi",
    )
    assert cat4 == "pc_carrier" and us4 == "verified_us" and rel4 == "relevant"
    assert "not buying intent" in reason4.lower()


@pytest.mark.asyncio
@respx.mock
async def test_texas_tdi_discovery_cross_source_merge_filters_and_csv(client: AsyncClient):
    headers = await _auth(client)

    respx.get(TDI_CARRIERS_URL).mock(
        return_value=httpx.Response(
            200,
            json=[
                {"company_name": "BROTHERHOOD MUTUAL INSURANCE COMPANY", "naic_id": "13528", "year": "2025", "type_cd": "Workers' Compensation", "col2": "10850"},
            ],
        )
    )
    respx.get(TDI_APPOINTMENTS_URL).mock(
        return_value=httpx.Response(
            200,
            json=[
                {"agency_name": "HIGGINBOTHAM INSURANCE AGENCY, INC.", "npn": "20762385", "city": "FT WORTH", "state": "TX", "appt_count": "692"},
                # Non-US state code should be excluded
                {"agency_name": "FOREIGN AGENCY LTD", "npn": "999999", "city": "TORONTO", "state": "ON", "appt_count": "100"},
            ],
        )
    )
    respx.get(TDI_AGENCIES_URL).mock(
        return_value=httpx.Response(
            200,
            json=[
                {"org_name": "Brazos Specialty Risk, LLC", "npn": "10157149", "agency_license_number": "1482577", "city": "SOUTHLAKE", "state": "TX", "license_type": "Managing General Agency", "license_issue_date": "2008-01-01T00:00:00.000"},
            ],
        )
    )

    pc_resp = await client.post("/api/v1/discovery/search", headers=headers, json={"source": "texas_tdi", "insurance_category": "pc_carrier"})
    assert pc_resp.status_code == 200
    pc_items = pc_resp.json()["results"]
    assert len(pc_items) == 1
    assert pc_items[0]["external_id"] == "NAIC:13528"
    assert pc_items[0]["website"] is None  # NEVER fabricates website
    assert pc_items[0]["relevance_classification"] == "relevant"

    brk_resp = await client.post("/api/v1/discovery/search", headers=headers, json={"source": "texas_tdi", "insurance_category": "insurance_brokerage"})
    assert brk_resp.status_code == 200
    assert len(brk_resp.json()["results"]) == 1  # Foreign ON row excluded

    mga_resp = await client.post("/api/v1/discovery/search", headers=headers, json={"source": "texas_tdi", "insurance_category": "mga"})
    assert mga_resp.status_code == 200
    assert mga_resp.json()["results"][0]["insurance_category"] == "mga"

    # Import regulatory carrier WITHOUT website (allowed with external_id + source_url)
    imp1 = await client.post(
        "/api/v1/companies",
        headers=headers,
        json={
            "name": pc_items[0]["name"],
            "insurance_category": "pc_carrier",
            "external_id": pc_items[0]["external_id"],
            "source_url": pc_items[0]["discovery_source_url"],
            "us_presence": "verified_us",
            "scale_indicator": pc_items[0]["scale_indicator"],
            "discovery_source": "texas_tdi",
            "location": "Licensed in Texas, US",
        },
    )
    assert imp1.status_code == 201, imp1.text
    assert imp1.json()["is_incomplete"] is True
    assert "official_website" in imp1.json()["missing_fields"]
    # MUST NOT auto-mark as qualified / high intent
    assert imp1.json()["qualification_status"] == "unreviewed"

    # Now bulk-import same company WITH verified official website -> merges into 1 record!
    imp2 = await client.post(
        "/api/v1/companies/bulk-import",
        headers=headers,
        json={
            "items": [
                {
                    "name": "Brotherhood Mutual Insurance Co.",
                    "website": "https://www.brotherhoodmutual.com",
                    "insurance_category": "pc_carrier",
                    "discovery_source": "wikidata",
                    "source_url": "https://www.wikidata.org/wiki/Q4975580",
                    "location": "Fort Wayne, IN",
                }
            ]
        },
    )
    assert imp2.status_code == 200
    assert imp2.json()["imported_count"] == 0
    assert imp2.json()["duplicate_count"] == 1

    # Verify merged record now has verified website and is no longer incomplete
    filtered = await client.get(
        "/api/v1/companies?insurance_category=pc_carrier&relevance_classification=relevant",
        headers=headers,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    comp = filtered.json()["items"][0]
    assert comp["domain"] == "brotherhoodmutual.com"
    assert comp["is_incomplete"] is False

    # Export CSV includes Stage 1 columns
    csv_resp = await client.get("/api/v1/reports/export/companies.csv?insurance_category=pc_carrier", headers=headers)
    assert csv_resp.status_code == 200
    header = csv_resp.text.splitlines()[0]
    for col in ("insurance_category", "relevance_classification", "discovery_source_url", "scale_indicator", "external_id"):
        assert col in header


@pytest.mark.asyncio
@respx.mock
async def test_wikidata_resolver_and_sec_edgar_us_only_filter(client: AsyncClient):
    headers = await _auth(client, "stage1-wd@ramain-test.io")

    # Reject surname match and accept verified US insurer match
    respx.get(WIKIDATA_API_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "search": [
                    {"id": "Q111", "label": "Sedgwick", "description": "family name"},
                    {"id": "Q140240376", "label": "Sedgwick Claims Management Services", "description": "American third-party claims administrator"},
                ]
            },
        )
    )
    respx.get(WIKIDATA_ENTITY_URL.format(qid="Q140240376")).mock(
        return_value=httpx.Response(
            200,
            json={
                "entities": {
                    "Q140240376": {
                        "claims": {
                            "P17": [{"mainsnak": {"datavalue": {"value": {"id": "Q30"}}}}],
                            "P856": [{"mainsnak": {"datavalue": {"value": "https://www.sedgwick.com"}}}],
                        }
                    }
                }
            },
        )
    )
    wd = WikidataAdapter()
    resolved = await wd.resolve_official_website("Sedgwick Claims Management Services")
    assert resolved is not None and resolved["domain"] == "sedgwick.com"

    # SEC EDGAR must exclude foreign issuers (Taipei F5, London X0)
    respx.get(EFTS_SEARCH_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "hits": {
                    "total": {"value": 3},
                    "hits": [
                        {"_source": {"ciks": ["0001512927"], "sics": ["6411"], "display_names": ["China United (CIK 0001512927)"], "biz_locations": ["Taipei City, F5"], "adsh": "1-2-3"}},
                        {"_source": {"ciks": ["0001140536"], "sics": ["6411"], "display_names": ["WTW PLC (CIK 0001140536)"], "biz_locations": ["London England, X0"], "adsh": "4-5-6"}},
                        {"_source": {"ciks": ["0000354190"], "sics": ["6411"], "display_names": ["GALLAGHER ARTHUR J & CO (AJG)"], "biz_locations": ["Itasca, IL"], "adsh": "0000354190-25-000012"}},
                    ],
                }
            },
        )
    )
    respx.get(SUBMISSIONS_URL.format(cik_padded="0000354190")).mock(
        return_value=httpx.Response(200, json={"name": "Arthur J. Gallagher & Co.", "website": "", "sicDescription": "Insurance Agents", "tickers": ["AJG"]})
    )
    sec_resp = await client.post(
        "/api/v1/discovery/search",
        headers=headers,
        json={"source": "sec_edgar", "insurance_category": "insurance_brokerage", "country": "United States"},
    )
    assert sec_resp.status_code == 200
    items = sec_resp.json()["results"]
    assert len(items) == 1
    assert items[0]["external_id"] == "CIK:0000354190"
    assert items[0]["us_presence"] == "verified_us"
