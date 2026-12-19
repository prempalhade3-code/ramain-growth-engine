"""Deep operational research intelligence: workflow detection, platform extraction,
3-level evidence classification (DIRECT / INDIRECT / HYPOTHESIS), 25/25/20/15/15 research
fit scoring, and 7-section structured company research profile generation (A-G).

Zero fabricated data:
- Never assumes a software platform unless literally present in an extracted excerpt.
- Never treats a bare job title, industry membership, or AI slogan as workflow proof.
- Never invents ROI percentages, savings figures, or processing volumes.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

DEFAULT_RESEARCH_WEIGHTS: Dict[str, int] = {
    "workflow_relevance": 25,
    "evidence_strength": 25,
    "capability_fit": 20,
    "complexity_scale": 15,
    "tech_friction": 15,
}

EVIDENCE_FINDING_CATEGORIES = {
    "manual_work",
    "repetitive_operations",
    "legacy_software",
    "multiple_systems",
    "document_processing",
    "high_volume_processing",
    "operational_hiring",
    "integration_challenges",
    "automation_initiatives",
    "other",
}


@dataclass(frozen=True)
class WorkflowSpec:
    key: str
    name: str
    phrases: Tuple[str, ...]
    finding_category: str
    process_summary: str
    ramain_application: str
    expected_benefit: str
    base_feasibility: str  # high | medium | low | unknown
    unknowns: str


WORKFLOW_SPECS: List[WorkflowSpec] = [
    WorkflowSpec(
        key="fnol",
        name="First Notice of Loss (FNOL)",
        phrases=("first notice of loss", "fnol", "report a claim online", "submit a claim", "file a claim", "24/7 claim reporting", "claim notice"),
        finding_category="document_processing",
        process_summary="Capturing initial loss details from policyholders, brokers, or email/phone forms and creating claim records in core systems.",
        ramain_application="AI employees can read incoming FNOL emails, PDFs, or web forms and populate the company's existing claims interface with exception review.",
        expected_benefit="Reduced manual intake effort and faster claim-record setup without replacing existing claims software.",
        base_feasibility="high",
        unknowns="Confirm share of FNOL arriving via unstructured email/PDF/portal versus direct API/EDI, and average weekly volume.",
    ),
    WorkflowSpec(
        key="claims_intake",
        name="Claims Intake & Triage",
        phrases=("claims intake", "claim intake", "claims triage", "claim registration", "opening claims", "new claim setup", "loss intake"),
        finding_category="repetitive_operations",
        process_summary="Reviewing incoming claims, validating coverage/policy identifiers, assigning handlers, and routing files.",
        ramain_application="Automate policy lookup, intake field entry, and routing steps across existing claims and policy screens.",
        expected_benefit="Fewer repetitive handoffs during initial triage so handlers focus on complex liability decisions.",
        base_feasibility="high",
        unknowns="Confirm whether intake rules are documented and which internal screens staff toggle between.",
    ),
    WorkflowSpec(
        key="claims_documentation",
        name="Claims Documentation & Loss Runs",
        phrases=("loss run", "loss runs", "claims documentation", "claim documentation", "supporting documentation", "claim file", "medical records review", "explanation of benefits"),
        finding_category="document_processing",
        process_summary="Collecting, organizing, indexing, and extracting structured details from loss runs, invoices, photos, medical records, and EOBs.",
        ramain_application="Extract fields from PDFs/attachments and upload structured notes and indexed documents directly into the claims repository.",
        expected_benefit="Lower manual document-handling effort and fewer missed details across claim files.",
        base_feasibility="medium",
        unknowns="Confirm document formats, average pages per file, and accuracy/compliance sign-off requirements.",
    ),
    WorkflowSpec(
        key="claims_data_entry",
        name="Claims Data Entry & Processing",
        phrases=("claims processing", "claim processing", "claims data entry", "keying claims", "claims payment entry", "adjudicating claims", "claims administration"),
        finding_category="manual_work",
        process_summary="Entering, verifying, and updating structured claim values, reserve notes, and payment details across claims systems.",
        ramain_application="Operate existing claims UI screens to perform structured data entry, cross-field checks, and routine updates under human oversight.",
        expected_benefit="Reduced repetitive keying workload and more consistent claim record updates.",
        base_feasibility="high",
        unknowns="Verify whether claims processing still relies on manual UI keying or is already automated via STP/APIs.",
    ),
    WorkflowSpec(
        key="claims_status_updates",
        name="Claims Status Updates & Coordination",
        phrases=("claim status", "claims status", "status updates", "transitioning between systems", "claim portal", "check claim status", "claims tracking"),
        finding_category="multiple_systems",
        process_summary="Checking claim progress across carrier/TPA portals, updating tracking logs, and relaying status notices.",
        ramain_application="Log into authorized portals, read claim status fields, and sync updates into internal trackers or case queues.",
        expected_benefit="Reduced repetitive status-checking across multiple portals and faster stakeholder visibility.",
        base_feasibility="high",
        unknowns="Confirm which portals are involved, MFA constraints, and update frequency.",
    ),
    WorkflowSpec(
        key="policy_administration",
        name="Policy Administration",
        phrases=("policy administration", "policy issuance", "policy endorsements", "endorsement processing", "policy renewals", "renewal processing", "policy form look up", "policy changes"),
        finding_category="repetitive_operations",
        process_summary="Handling endorsements, renewals, policy issuance, form lookups, and mid-term account updates across policy systems.",
        ramain_application="Navigate policy-admin screens to apply approved endorsements, verify renewal forms, and update records.",
        expected_benefit="Reduced administrative backlog during renewal peaks without engineering integration projects.",
        base_feasibility="medium",
        unknowns="Confirm share of policy changes handled manually vs self-service or automated STP.",
    ),
    WorkflowSpec(
        key="underwriting_submissions",
        name="Underwriting Submission Processing",
        phrases=("underwriting submission", "submission intake", "acord form", "acord application", "submission clearance", "quote request", "application processing", "binding authority"),
        finding_category="document_processing",
        process_summary="Receiving broker submissions (emails, ACORD PDFs, spreadsheets), clearing duplicates, keying exposure data, and preparing rating inputs.",
        ramain_application="Parse ACORD/PDF submission packages and key structured exposure records into underwriting/rating UIs.",
        expected_benefit="Faster submission turnaround and fewer manual keying steps before underwriter review.",
        base_feasibility="high",
        unknowns="Confirm submission channels, rating platforms used, and human underwriter review gates.",
    ),
    WorkflowSpec(
        key="risk_info_processing",
        name="Risk Information & SOV Processing",
        phrases=("statement of values", "sov ", "exposure data", "risk information", "loss history", "schedule of locations", "risk engineering report"),
        finding_category="document_processing",
        process_summary="Normalizing spreadsheets, schedules of values, loss histories, and inspection reports for underwriting review.",
        ramain_application="Reformat spreadsheet/PDF schedules and enter validated risk attributes into underwriting software.",
        expected_benefit="Less manual spreadsheet cleanup and faster risk-review preparation.",
        base_feasibility="medium",
        unknowns="Confirm typical spreadsheet variability and validation rules.",
    ),
    WorkflowSpec(
        key="coi_processing",
        name="Certificate of Insurance (COI) Processing",
        phrases=("certificate of insurance", "certificates of insurance", "coi request", "coi processing", "acord 25", "proof of insurance", "auto id card"),
        finding_category="repetitive_operations",
        process_summary="Generating, reviewing, and issuing certificates of insurance, endorsements, and proof-of-coverage requests.",
        ramain_application="Retrieve active policy limits from existing systems, prepare COIs, and route approved certificates for dispatch.",
        expected_benefit="Reduced repetitive certificate turnaround time during client requests.",
        base_feasibility="high",
        unknowns="Verify whether COI issuance is already automated via agency portal self-service.",
    ),
    WorkflowSpec(
        key="premium_reconciliation",
        name="Premium & Agency Bill Reconciliation",
        phrases=("premium reconciliation", "agency bill", "direct bill", "commission reconciliation", "bordereau", "bordereaux", "account reconciliation", "manual reconciliation"),
        finding_category="manual_work",
        process_summary="Matching carrier statements, bordereaux files, agency-bill remittances, and general-ledger entries to resolve variances.",
        ramain_application="Cross-check spreadsheets and billing portal statements inside accounting/agency systems and flag discrepancies.",
        expected_benefit="Fewer manual line-item checks and faster monthly close reconciliation.",
        base_feasibility="medium",
        unknowns="Confirm monthly statement volume, formats, and variance approval thresholds.",
    ),
    WorkflowSpec(
        key="billing_ap_processing",
        name="Billing, Invoices & Accounts Payable",
        phrases=("invoice processing", "accounts payable", "supplier invoice", "three-way match", "3-way match", "payment processing", "billing operations", "medical billing"),
        finding_category="manual_work",
        process_summary="Processing vendor/claimant invoices, validating approvals, coding line items, and entering payments in ERP/accounting software.",
        ramain_application="Read PDF invoices, verify against PO/claim records in browser/ERP interfaces, and stage payment entries for approval.",
        expected_benefit="Reduced manual invoice keying and fewer approval handoff delays.",
        base_feasibility="high",
        unknowns="Confirm invoice volume, ERP software, and whether OCR/AP automation is already deployed.",
    ),
    WorkflowSpec(
        key="broker_carrier_exchange",
        name="Broker & Carrier Portal Exchange",
        phrases=("carrier portal", "broker portal", "agency portal", "multiple portals", "vendor portal", "third-party portal", "switching between", "between systems", "portal login", "partner portal"),
        finding_category="multiple_systems",
        process_summary="Transferring quotes, policy documents, claims notes, and updates between disconnected broker, carrier, and client portals.",
        ramain_application="Operate multiple web portals via browser UI interactions to transfer structured data without waiting on custom APIs.",
        expected_benefit="Eliminates repetitive dual entry between broker/agency systems and carrier portals.",
        base_feasibility="high",
        unknowns="Verify specific portals used, API availability, and authentication/MFA policy.",
    ),
    WorkflowSpec(
        key="document_verification",
        name="Document Verification & Indexing",
        phrases=("document verification", "document processing", "document indexing", "document extraction", "pdf forms", "email attachments", "scanning and indexing", "data validation"),
        finding_category="document_processing",
        process_summary="Verifying submitted PDFs/forms for completeness, renaming/indexing files, and flagging missing fields.",
        ramain_application="Inspect incoming documents, verify required fields, index files into DMS/core systems, and log missing items.",
        expected_benefit="Reduced manual document sorting and faster completeness checks.",
        base_feasibility="medium",
        unknowns="Confirm document classes, error tolerance, and existing OCR/DMS tooling.",
    ),
    WorkflowSpec(
        key="customer_onboarding",
        name="Client & Policyholder Onboarding",
        phrases=("client onboarding", "customer onboarding", "policyholder onboarding", "account setup", "new account onboarding", "producer onboarding", "agent onboarding"),
        finding_category="repetitive_operations",
        process_summary="Setting up new insured, producer, or vendor accounts across CRM, policy, billing, and portal systems.",
        ramain_application="Mirror verified onboarding fields across existing web/desktop systems with human approval checkpoints.",
        expected_benefit="Shorter onboarding cycles and fewer manual duplicate-entry errors across internal apps.",
        base_feasibility="medium",
        unknowns="Confirm how many internal systems require account setup during onboarding.",
    ),
    WorkflowSpec(
        key="compliance_admin",
        name="Compliance & Regulatory Administration",
        phrases=("compliance reporting", "regulatory filing", "statutory reporting", "audit preparation", "state licensing", "surplus lines filing", "license tracking", "compliance administration"),
        finding_category="repetitive_operations",
        process_summary="Preparing state filings, tracking producer/agency licenses, compiling audit packets, and logging compliance attestations.",
        ramain_application="Gather required source fields from internal apps, populate staging forms/spreadsheets, and track deadlines for compliance review.",
        expected_benefit="Lower administrative burden during state audit and filing windows.",
        base_feasibility="low",
        unknowns="Confirm regulatory review controls and whether human-in-the-loop sign-off satisfies internal compliance rules.",
    ),
]

PLATFORM_PATTERNS: List[Tuple[str, str, str]] = [
    ("Guidewire ClaimCenter", "guidewire claimcenter", "Claims System"),
    ("Guidewire PolicyCenter", "guidewire policycenter", "Policy Admin"),
    ("Guidewire BillingCenter", "guidewire billingcenter", "Billing System"),
    ("Guidewire", "guidewire", "Core Insurance Suite"),
    ("Duck Creek", "duck creek", "Core Insurance Suite"),
    ("Applied Epic", "applied epic", "Agency Management System"),
    ("AMS360", "ams360", "Agency Management System"),
    ("Vertafore", "vertafore", "Agency/Broker Software"),
    ("Majesco", "majesco", "Core Insurance Suite"),
    ("Origami Risk", "origami risk", "RMIS / Claims Platform"),
    ("Sapiens", "sapiens", "Core Insurance Suite"),
    ("ImageRight", "imageright", "Document Management"),
    ("OnBase", "onbase", "Document Management"),
    ("DocuSign", "docusign", "eSignature"),
    ("Salesforce", "salesforce", "CRM"),
    ("ServiceNow", "servicenow", "ITSM / Workflow"),
    ("Workday", "workday", "ERP / HR / ATS"),
    ("SAP", " sap ", "ERP"),
    ("Oracle", "oracle", "ERP / Database"),
    ("NetSuite", "netsuite", "ERP / Accounting"),
    ("QuickBooks", "quickbooks", "Accounting"),
    ("SharePoint", "sharepoint", "Document Collaboration"),
    ("Microsoft Excel", "microsoft excel", "Spreadsheets"),
    ("AS/400", "as/400", "Legacy Mainframe"),
    ("AS400", "as400", "Legacy Mainframe"),
    ("Mainframe", "mainframe", "Legacy System"),
    ("Citrix", "citrix", "Virtual Desktop"),
    ("ACORD", "acord", "Insurance Form Standard"),
    ("UiPath", "uipath", "RPA Tool"),
    ("Blue Prism", "blue prism", "RPA Tool"),
    ("Automation Anywhere", "automation anywhere", "RPA Tool"),
    ("Power Automate", "power automate", "Automation Tool"),
]

LEGACY_TECH_TERMS = (
    "legacy system", "legacy software", "legacy application", "mainframe", "as/400", "as400",
    "citrix", "disparate systems", "multiple systems", "transitioning between systems",
    "without api", "no api", "manual transfer", "manual handoff", "dual entry", "re-key", "rekey",
    "spreadsheet", "excel", "fax", "pdf form", "paper-based", "email attachments",
)

AUTOMATION_INITIATIVE_TERMS = (
    "digital transformation", "workflow automation", "intelligent automation",
    "process automation", "rpa", "robotic process automation", "modernizing",
    "system modernization", "claims modernization",
)

DUTY_ACTION_VERBS = re.compile(
    r"\b(process|processes|processing|reconcile|reconciles|reconciling|verify|verifies|verifying|"
    r"review|reviews|reviewing|update|updates|updating|coordinate|coordinates|prepare|prepares|"
    r"upload|uploads|audit|audits|triage|triages|validate|validates|index|indexes|compile|compiles|"
    r"track|tracks|log|logs|key|keying|"
    r"enter(?:s|ing)?\s+(?:data|claim|claims|policy|policies|invoice|invoices|details|records?|information|orders?|acord|notes?|payments?|loss|submission|submissions)|"
    r"submit(?:s|ting)?\s+(?:acord|filings?|invoices?|submissions?|applications?|reports?|bordereaux?))\b",
    re.IGNORECASE,
)

JOB_TITLE_TERMS = (
    "claims processor", "claims specialist", "claims examiner", "claims adjuster",
    "insurance operations specialist", "underwriting assistant", "policy administration specialist",
    "policy processor", "data entry specialist", "data entry clerk", "reconciliation specialist",
    "billing specialist", "accounts payable specialist", "ap specialist", "ap clerk",
    "operations coordinator", "operations specialist", "document processing specialist",
    "submission specialist", "intake coordinator",
)

CONTRADICTORY_PATTERNS: List[Tuple[str, str, int]] = [
    ("fully automated straight-through", "Source claims workflows are already fully automated straight-through.", 15),
    ("100% straight-through processing", "Source claims 100% straight-through processing.", 15),
    ("api-first headless", "Source positions architecture as API-first headless.", 10),
    ("we are an ai automation platform", "Appears to be an AI automation vendor rather than an operations buyer.", 25),
    ("autonomous ai employees", "Direct competitor phrasing matching RamAIn's own product category.", 30),
    ("robotic process automation platform", "Appears to sell RPA software rather than buy operational automation.", 25),
]

MARKETING_NOISE_RE = re.compile(
    r"\b(cookie policy|privacy policy|terms of (use|service)|all rights reserved|"
    r"subscribe to our newsletter|accept cookies|manage preferences|equal opportunity employer|"
    r"follow us on|skip to (main )?content|javascript is required|"
    r"paying your deductible|log in to your account|sign in to your account|before proceeding to|"
    r"view information about your existing claim|manage your claims administration relationship)\b",
    re.IGNORECASE,
)

CONSUMER_CTA_PHRASES = {
    "file a claim",
    "submit a claim",
    "report a claim online",
    "check claim status",
    "claim status",
    "claim notice",
    "24/7 claim reporting",
}

NEGATION_RE = re.compile(
    r"\b(eliminate|eliminates|eliminating|say goodbye to|no more|without|reduces?)\s+"
    r"(manual|repetitive|re-?keying|data entry|spreadsheets?)\b",
    re.IGNORECASE,
)

HIGH_VOLUME_TERMS = (
    "thousands of claims", "millions of claims", "thousands of policies", "millions of policies",
    "thousands of invoices", "millions of transactions", "high-volume", "high volume",
    "backlog", "24/7 claims", "nationwide claims",
)

INTEGRATION_CHALLENGE_TERMS = (
    "transitioning between systems", "legacy system", "legacy software", "disparate systems",
    "without api", "no api", "manual transfer", "manual handoff", "dual entry", "multiple portals",
    "switching between", "between systems", "siloed systems", "fragmented systems",
)


def extract_platforms_from_text(text: str) -> List[Dict[str, str]]:
    """Return ONLY platforms/systems literally present in text (never assumed)."""
    low = f" {text.lower()} "
    found: List[Dict[str, str]] = []
    seen = set()
    for label, token, role in PLATFORM_PATTERNS:
        if token in low and label not in seen:
            # Guard short tokens like 'sap' or 'acord' via word boundary check
            if token.strip() in {"sap", "acord", "citrix", "oracle", "majesco", "sapiens", "onbase"}:
                if not re.search(rf"\b{re.escape(token.strip())}\b", text, re.IGNORECASE):
                    continue
            seen.add(label)
            found.append({"name": label, "category": role})
    return found


def classify_evidence_level(
    page_type: str,
    source_type: str,
    has_duty_verb: bool,
    finding_category: str,
    is_contradictory: bool,
) -> str:
    """Strict 3-level epistemic taxonomy: DIRECT | INDIRECT | HYPOTHESIS.

    Consumer FAQ/help/claims portal pages NEVER earn DIRECT status solely for
    mentioning claims, deductibles, or self-service actions.
    """
    if is_contradictory:
        return "DIRECT"
    if source_type in {"job_posting", "manual"} and (
        has_duty_verb or finding_category in {"legacy_software", "multiple_systems", "integration_challenges", "manual_work"}
    ):
        return "DIRECT"
    if page_type in {"careers", "docs"} and (
        has_duty_verb or finding_category in {"legacy_software", "integration_challenges", "manual_work"}
    ):
        return "DIRECT"
    if finding_category in {"legacy_software", "integration_challenges", "manual_work"} and has_duty_verb:
        return "DIRECT"
    return "INDIRECT"


def analyze_page_for_workflows_and_evidence(
    *,
    sentences: List[str],
    source_url: str,
    page_title: str,
    page_type: str,
    source_type: str = "website",
    publisher: Optional[str] = None,
    published_at: Optional[str] = None,
    extraction_method: str = "http_bs4",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]], List[Dict[str, Any]]]:
    """Analyze clean sentences for:
    1) Evidence records (with DIRECT/INDIRECT levels, category, workflow_name, notes)
    2) Verified platforms/systems literally cited
    3) Contradictory findings
    """
    pub_name = publisher or urlparse(source_url).netloc.removeprefix("www.")
    findings: List[Dict[str, Any]] = []
    platforms_found: List[Dict[str, str]] = []
    seen_platform_names: set[str] = set()
    contradictions: List[Dict[str, Any]] = []
    seen_wf_on_page: set[str] = set()
    seen_cat_on_page: set[str] = set()

    for sent in sentences:
        if MARKETING_NOISE_RE.search(sent) or sent.strip().endswith("?"):
            continue
        low = sent.lower()

        # Check contradictory evidence first (not skipped by negation)
        for c_phrase, c_reason, c_penalty in CONTRADICTORY_PATTERNS:
            if c_phrase in low and c_phrase not in seen_cat_on_page:
                seen_cat_on_page.add(c_phrase)
                item = {
                    "evidence_title": f"Contradictory signal: {c_phrase}",
                    "source_url": source_url,
                    "source_type": source_type,
                    "publisher": pub_name,
                    "published_at": published_at,
                    "page_title": page_title[:300] if page_title else None,
                    "page_type": page_type,
                    "observed_fact": c_reason,
                    "excerpt": sent[:450],
                    "finding_category": "automation_initiatives",
                    "confidence_level": "medium",
                    "evidence_level": "DIRECT",
                    "workflow_name": None,
                    "research_notes": "Contradictory indicator that may reduce RamAIn automation fit.",
                    "is_contradictory": True,
                    "extraction_method": extraction_method,
                    "penalty": c_penalty,
                }
                contradictions.append(item)
                findings.append(item)

        if NEGATION_RE.search(sent):
            continue

        # Detect literally named software platforms in context
        sent_platforms = extract_platforms_from_text(sent)
        for pl in sent_platforms:
            if pl["name"] not in seen_platform_names:
                seen_platform_names.add(pl["name"])
                platforms_found.append(pl)

        has_duty_verb = bool(DUTY_ACTION_VERBS.search(sent))
        is_job_duty = any(t in low for t in JOB_TITLE_TERMS) and has_duty_verb

        # 1. Operational Hiring — ONLY on careers/docs/job_posting AND MUST contain a real duty verb (never bare title or brand slogan!)
        if page_type in {"careers", "docs", "manual"} or source_type == "job_posting":
            role_hit = next((rt for rt in JOB_TITLE_TERMS if rt in low), None)
            if role_hit and has_duty_verb and "operational_hiring" not in seen_cat_on_page:
                seen_cat_on_page.add("operational_hiring")
                findings.append(
                    {
                        "evidence_title": f"Operational role duties: {role_hit.title()}",
                        "source_url": source_url,
                        "source_type": "job_posting" if source_type == "job_posting" else source_type,
                        "publisher": pub_name,
                        "published_at": published_at,
                        "page_title": page_title[:300] if page_title else None,
                        "page_type": page_type,
                        "observed_fact": f"Job/careers text describes responsibilities for '{role_hit}'.",
                        "excerpt": sent[:450],
                        "finding_category": "operational_hiring",
                        "confidence_level": "high" if is_job_duty else "medium",
                        "evidence_level": "DIRECT",
                        "workflow_name": None,
                        "research_notes": "Extracted duty text (not bare title alone). Verify posting is currently open and reflects ongoing volume.",
                        "is_contradictory": False,
                        "extraction_method": extraction_method,
                        "platforms": [p["name"] for p in sent_platforms],
                    }
                )

        # 2. Specific Insurance Operational Workflows (15 specs)
        for wf in WORKFLOW_SPECS:
            if wf.key in seen_wf_on_page:
                continue
            hit = next((p for p in wf.phrases if p in low), None)
            if not hit:
                continue
            # Avoid pure consumer navigation CTAs/blurbs unless sentence carries internal operational context
            if hit in CONSUMER_CTA_PHRASES and (len(sent) < 75 or not has_duty_verb):
                continue
            if hit == "policy changes" and ("account" in low or "login" in low or "sign in" in low or len(sent) < 65):
                continue
            seen_wf_on_page.add(wf.key)
            ev_level = classify_evidence_level(page_type, source_type, has_duty_verb, wf.finding_category, False)
            conf = "high" if (ev_level == "DIRECT" and (has_duty_verb or sent_platforms)) else ("medium" if ev_level == "DIRECT" else "low")
            findings.append(
                {
                    "evidence_title": f"{wf.name} ({ev_level})",
                    "source_url": source_url,
                    "source_type": source_type,
                    "publisher": pub_name,
                    "published_at": published_at,
                    "page_title": page_title[:300] if page_title else None,
                    "page_type": page_type,
                    "observed_fact": f"Observed '{hit}' referencing {wf.name.lower()} on public {page_type} page.",
                    "excerpt": sent[:450],
                    "finding_category": wf.finding_category,
                    "confidence_level": conf,
                    "evidence_level": ev_level,
                    "workflow_key": wf.key,
                    "workflow_name": wf.name,
                    "research_notes": (
                        f"Direct operational phrasing extracted from {page_type} source."
                        if ev_level == "DIRECT"
                        else f"Indirect reference on {page_type} page; full manual workflow requires verification."
                    ),
                    "is_contradictory": False,
                    "extraction_method": extraction_method,
                    "platforms": [p["name"] for p in sent_platforms],
                }
            )
            break  # One workflow classification per sentence avoids duplicate spam

        # 3. Technology / Integration friction & legacy software signals
        int_hit = next((t for t in INTEGRATION_CHALLENGE_TERMS if t in low), None)
        if int_hit and "integration_challenges" not in seen_cat_on_page:
            seen_cat_on_page.add("integration_challenges")
            is_leg = any(lt in int_hit for lt in ("legacy", "mainframe", "as/400", "as400", "citrix"))
            fcat = "legacy_software" if is_leg else "integration_challenges"
            ev_level = "DIRECT" if (has_duty_verb or "transitioning between systems" in low or is_leg) else "INDIRECT"
            findings.append(
                {
                    "evidence_title": f"System / integration friction: {int_hit}",
                    "source_url": source_url,
                    "source_type": source_type,
                    "publisher": pub_name,
                    "published_at": published_at,
                    "page_title": page_title[:300] if page_title else None,
                    "page_type": page_type,
                    "observed_fact": f"Public text explicitly mentions '{int_hit}'.",
                    "excerpt": sent[:450],
                    "finding_category": fcat,
                    "confidence_level": "high" if ev_level == "DIRECT" else "medium",
                    "evidence_level": ev_level,
                    "workflow_name": "Broker & Carrier Portal Exchange" if "portal" in int_hit else "Claims Status Updates & Coordination",
                    "research_notes": "Verify specific software versions, API availability, and manual handoff frequency.",
                    "is_contradictory": False,
                    "extraction_method": extraction_method,
                    "platforms": [p["name"] for p in sent_platforms],
                }
            )

        # 4. Automation initiatives (informational only — NEVER treated as proof of buying intent!)
        auto_hit = next((t for t in AUTOMATION_INITIATIVE_TERMS if t in low), None)
        if auto_hit and "automation_initiatives" not in seen_cat_on_page:
            seen_cat_on_page.add("automation_initiatives")
            findings.append(
                {
                    "evidence_title": f"Automation / modernization initiative: {auto_hit}",
                    "source_url": source_url,
                    "source_type": source_type,
                    "publisher": pub_name,
                    "published_at": published_at,
                    "page_title": page_title[:300] if page_title else None,
                    "page_type": page_type,
                    "observed_fact": f"Public source mentions '{auto_hit}'. General automation interest does NOT prove need for RamAIn.",
                    "excerpt": sent[:450],
                    "finding_category": "automation_initiatives",
                    "confidence_level": "low",
                    "evidence_level": "INDIRECT",
                    "workflow_name": None,
                    "research_notes": "Contextual signal only; does not establish an unmet manual workflow problem.",
                    "is_contradictory": False,
                    "extraction_method": extraction_method,
                    "platforms": [p["name"] for p in sent_platforms],
                }
            )

        # 5. High-volume operational cues
        vol_hit = next((t for t in HIGH_VOLUME_TERMS if t in low), None)
        if vol_hit and "high_volume_processing" not in seen_cat_on_page:
            seen_cat_on_page.add("high_volume_processing")
            findings.append(
                {
                    "evidence_title": f"Volume / throughput indicator: {vol_hit}",
                    "source_url": source_url,
                    "source_type": source_type,
                    "publisher": pub_name,
                    "published_at": published_at,
                    "page_title": page_title[:300] if page_title else None,
                    "page_type": page_type,
                    "observed_fact": f"Public text references '{vol_hit}'.",
                    "excerpt": sent[:450],
                    "finding_category": "high_volume_processing",
                    "confidence_level": "medium",
                    "evidence_level": "INDIRECT",
                    "workflow_name": None,
                    "research_notes": "Confirm exact monthly/annual transaction volume directly with the company.",
                    "is_contradictory": False,
                    "extraction_method": extraction_method,
                    "platforms": [p["name"] for p in sent_platforms],
                }
            )

        # 6. Explicit named platform evidence (DIRECT only with 2+ platforms OR operational duty/careers/docs context)
        if sent_platforms and page_type in {"technology", "operations", "careers", "claims", "underwriting", "docs", "case_study"} and "multiple_systems" not in seen_cat_on_page:
            seen_cat_on_page.add("multiple_systems")
            pl_names = ", ".join(p["name"] for p in sent_platforms)
            is_strong_stack = len(sent_platforms) >= 2 or (
                (page_type in {"careers", "docs"} or source_type == "job_posting") and has_duty_verb
            )
            pl_level = "DIRECT" if is_strong_stack else "INDIRECT"
            pl_conf = "medium" if is_strong_stack else "low"
            pl_cat = "multiple_systems" if len(sent_platforms) >= 2 else "other"
            findings.append(
                {
                    "evidence_title": f"Named software platform(s): {pl_names}",
                    "source_url": source_url,
                    "source_type": source_type,
                    "publisher": pub_name,
                    "published_at": published_at,
                    "page_title": page_title[:300] if page_title else None,
                    "page_type": page_type,
                    "observed_fact": f"Public {page_type} text explicitly references: {pl_names}.",
                    "excerpt": sent[:450],
                    "finding_category": pl_cat,
                    "confidence_level": pl_conf,
                    "evidence_level": pl_level,
                    "workflow_name": None,
                    "research_notes": (
                        "Platform literally mentioned in operational context; verify whether staff use it for manual UI work."
                        if is_strong_stack
                        else "Single vendor/platform mention on public page; does not prove multi-system friction by itself."
                    ),
                    "is_contradictory": False,
                    "extraction_method": extraction_method,
                    "platforms": [p["name"] for p in sent_platforms],
                }
            )

    return findings, platforms_found, contradictions


def build_workflow_opportunity(finding: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Map an observed evidence item to a structured RamAIn opportunity (strictly HYPOTHESIS)."""
    if finding.get("is_contradictory"):
        return None
    wf_key = finding.get("workflow_key")
    spec = next((w for w in WORKFLOW_SPECS if w.key == wf_key), None)
    if spec is None:
        return None

    platforms = finding.get("platforms") or []
    ev_level = str(finding.get("evidence_level") or "INDIRECT")
    feasibility = spec.base_feasibility if ev_level == "DIRECT" else ("medium" if spec.base_feasibility == "high" else "unknown")

    return {
        "signal_category": spec.finding_category,
        "workflow_name": spec.name,
        "process_summary": spec.process_summary,
        "departments_roles": "Operations / Claims / Underwriting / Finance (verify exact department owner)",
        "employee_tasks": f"Observed text: \"{str(finding.get('excerpt') or '')[:220]}\"",
        "systems_involved": ", ".join(platforms) if platforms else "Not publicly confirmed",
        "manual_indicators": (
            f"{ev_level} public signal ({finding.get('finding_category')}) on {finding.get('page_type')} page."
        ),
        "possible_problem": f"[Hypothesis] Potential repetitive or manual steps inside {spec.name.lower()} based on observed public evidence.",
        "ramain_use_case": spec.ramain_application,
        "expected_benefit": spec.expected_benefit,
        "feasibility": feasibility,
        "evidence_level": "HYPOTHESIS",
        "confidence_level": "medium" if ev_level == "DIRECT" else "low",
        "confidence_score": 0.78 if ev_level == "DIRECT" else 0.52,
        "missing_information": spec.unknowns,
    }


def compute_research_fit_tier(score: int) -> str:
    if score >= 80:
        return "strong_fit"
    if score >= 60:
        return "potential_fit"
    if score >= 40:
        return "weak_fit"
    return "insufficient_evidence"


def compute_research_fit_score(
    *,
    evidence_rows: List[Any],
    signal_rows: List[Any],
    platforms_found: List[Dict[str, str]],
    scale_indicator: Optional[str],
    employee_count: Optional[int],
    weights: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """Transparent 25/25/20/15/15 Research Fit Score (NOT buying intent!).

    Zero points awarded based solely on company size or insurance industry membership
    when no operational evidence exists.
    """
    w = {**DEFAULT_RESEARCH_WEIGHTS, **(weights or {})}

    non_contra = [e for e in evidence_rows if not getattr(e, "is_contradictory", False)]
    contra = [e for e in evidence_rows if getattr(e, "is_contradictory", False)]
    direct_ev = [e for e in non_contra if getattr(e, "evidence_level", "") == "DIRECT"]
    indirect_ev = [e for e in non_contra if getattr(e, "evidence_level", "") == "INDIRECT"]
    distinct_workflows = sorted({getattr(s, "workflow_name", None) for s in signal_rows if getattr(s, "workflow_name", None)})
    distinct_sources = sorted({getattr(e, "source_url", "") for e in non_contra if getattr(e, "source_url", "")})
    direct_ids = [str(e.id) for e in direct_ev[:10]]
    all_ev_ids = [str(e.id) for e in non_contra[:10]]
    has_operational_evidence = len(non_contra) > 0

    # 1. Operational workflow relevance (25)
    wf_max = int(w["workflow_relevance"])
    if len(distinct_workflows) >= 2 and direct_ev:
        wf_pts = wf_max
        wf_reason = f"{len(distinct_workflows)} distinct insurance workflows identified with direct supporting evidence."
    elif len(distinct_workflows) >= 1 and direct_ev:
        wf_pts = round(wf_max * 0.8)
        wf_reason = f"Identified workflow ({distinct_workflows[0]}) supported by direct evidence."
    elif len(distinct_workflows) >= 1:
        wf_pts = round(wf_max * 0.5)
        wf_reason = f"Indirect reference to {len(distinct_workflows)} workflow(s); direct task evidence not yet verified."
    else:
        wf_pts = 0
        wf_reason = "No specific company operational workflow established from public evidence."

    # 2. Strength of supporting evidence (25)
    ev_max = int(w["evidence_strength"])
    if len(direct_ev) >= 3 and len(distinct_sources) >= 2:
        ev_pts = ev_max
        ev_reason = f"{len(direct_ev)} direct evidence items across {len(distinct_sources)} distinct sources."
    elif len(direct_ev) >= 2:
        ev_pts = round(ev_max * 0.8)
        ev_reason = f"{len(direct_ev)} direct evidence items captured."
    elif len(direct_ev) == 1:
        ev_pts = round(ev_max * 0.6)
        ev_reason = "1 direct evidence item; additional corroborating sources needed."
    elif len(indirect_ev) >= 2:
        ev_pts = round(ev_max * 0.36)
        ev_reason = f"Indirect evidence only ({len(indirect_ev)} items); no direct workflow task proof."
    elif len(indirect_ev) == 1:
        ev_pts = round(ev_max * 0.2)
        ev_reason = "Single indirect signal only; weak supporting evidence."
    else:
        ev_pts = 0
        ev_reason = "No direct or indirect operational evidence found."

    # 3. Potential RamAIn capability fit (20)
    cap_max = int(w["capability_fit"])
    high_feas = [s for s in signal_rows if getattr(s, "feasibility", "") == "high"]
    manual_or_doc_cats = {getattr(e, "finding_category", "") for e in non_contra} & {
        "manual_work", "repetitive_operations", "document_processing", "multiple_systems", "legacy_software", "integration_challenges"
    }
    if high_feas and direct_ev:
        cap_pts = cap_max
        cap_reason = f"High-feasibility browser/UI workflow opportunity aligned with RamAIn ({len(high_feas)} mapping(s))."
    elif manual_or_doc_cats and direct_ev:
        cap_pts = round(cap_max * 0.75)
        cap_reason = f"Evidence spans RamAIn-relevant categories: {', '.join(sorted(manual_or_doc_cats))}."
    elif manual_or_doc_cats:
        cap_pts = round(cap_max * 0.45)
        cap_reason = "Indirect fit to RamAIn document/portal capabilities; manual effort unconfirmed."
    else:
        cap_pts = 0
        cap_reason = "Insufficient evidence of computer-based repetitive work suited to RamAIn."

    # 4. Operational complexity & scale (15) — NEVER awards points without operational evidence!
    sc_max = int(w["complexity_scale"])
    if not has_operational_evidence:
        sc_pts = 0
        sc_reason = "No operational evidence found; scale alone does not earn research-fit points."
    else:
        has_vol = any(getattr(e, "finding_category", "") == "high_volume_processing" for e in non_contra)
        has_emp = bool(employee_count and employee_count >= 100)
        has_reg_scale = bool(scale_indicator)
        if has_vol or (has_emp and has_reg_scale):
            sc_pts = sc_max
            sc_reason = "Public scale/volume indicators reinforce operational complexity."
        elif has_reg_scale or has_emp:
            sc_pts = round(sc_max * 0.67)
            sc_reason = f"Verified scale signal present ({scale_indicator or f'{employee_count} employees'})."
        else:
            sc_pts = round(sc_max * 0.2)
            sc_reason = "No verified transaction volume or headcount scale found."

    # 5. Technology or integration friction (15)
    tf_max = int(w["tech_friction"])
    friction_ev = [
        e for e in non_contra if getattr(e, "finding_category", "") in {"legacy_software", "multiple_systems", "integration_challenges"}
    ]
    if friction_ev and any(getattr(e, "evidence_level", "") == "DIRECT" for e in friction_ev):
        tf_pts = tf_max
        tf_reason = "Direct public evidence of legacy software, multiple portals, or system transition friction."
    elif friction_ev:
        tf_pts = round(tf_max * 0.6)
        tf_reason = "Indirect technology/multi-system signal present."
    elif platforms_found:
        tf_pts = round(tf_max * 0.4)
        tf_reason = f"Named software platform(s) detected ({', '.join(p['name'] for p in platforms_found[:4])}); friction unconfirmed."
    else:
        tf_pts = 0
        tf_reason = "No public evidence of software stack, legacy systems, or integration friction."

    # Contradictory evidence penalty
    penalty = 0
    if contra:
        penalty = min(40, len(contra) * 15)

    raw_score = wf_pts + ev_pts + cap_pts + sc_pts + tf_pts
    total_score = max(0, min(100, raw_score - penalty))
    # Cap indirect-only companies below strong_fit (80)
    if not direct_ev:
        total_score = min(total_score, 59)

    tier = compute_research_fit_tier(total_score)
    if len(direct_ev) >= 2 and len(distinct_sources) >= 2:
        confidence = "high"
    elif len(direct_ev) >= 1:
        confidence = "medium"
    elif len(indirect_ev) >= 1:
        confidence = "low"
    else:
        confidence = "none"

    return {
        "score": total_score,
        "raw_score": raw_score,
        "penalty": -penalty if penalty else 0,
        "fit_tier": tier,
        "confidence": confidence,
        "breakdown": {
            "workflow_relevance": {"points": wf_pts, "max": wf_max, "reason": wf_reason, "evidence_ids": all_ev_ids[:5]},
            "evidence_strength": {"points": ev_pts, "max": ev_max, "reason": ev_reason, "evidence_ids": direct_ids or all_ev_ids[:5]},
            "capability_fit": {"points": cap_pts, "max": cap_max, "reason": cap_reason, "evidence_ids": all_ev_ids[:5]},
            "complexity_scale": {"points": sc_pts, "max": sc_max, "reason": sc_reason, "evidence_ids": all_ev_ids[:3]},
            "tech_friction": {"points": tf_pts, "max": tf_max, "reason": tf_reason, "evidence_ids": [str(e.id) for e in friction_ev[:5]]},
            "contradictory_penalty": {
                "points": -penalty if penalty else 0,
                "max": 0,
                "reason": (
                    f"Deducted {penalty} pts for {len(contra)} contradictory evidence indicator(s)."
                    if contra
                    else "No contradictory evidence detected."
                ),
                "evidence_ids": [str(e.id) for e in contra],
            },
        },
        "direct_count": len(direct_ev),
        "indirect_count": len(indirect_ev),
        "hypothesis_count": len(signal_rows),
        "contradictory_count": len(contra),
        "workflows": distinct_workflows,
    }


def build_research_profile_and_conclusion(
    *,
    company: Any,
    sources: List[Any],
    evidence_rows: List[Any],
    signal_rows: List[Any],
    platforms_found: List[Dict[str, str]],
    missing_info: List[str],
    score_result: Dict[str, Any],
) -> Tuple[Dict[str, Any], str]:
    """Build the 7-section structured Company Research Profile (A-G) and factual conclusion."""
    non_contra = [e for e in evidence_rows if not getattr(e, "is_contradictory", False)]
    direct_ev = [e for e in non_contra if getattr(e, "evidence_level", "") == "DIRECT"]
    indirect_ev = [e for e in non_contra if getattr(e, "evidence_level", "") == "INDIRECT"]
    contra_ev = [e for e in evidence_rows if getattr(e, "is_contradictory", False)]
    workflows = score_result.get("workflows") or []

    legacy_signals = [e.observed_fact for e in non_contra if e.finding_category == "legacy_software"]
    integration_signals = [e.observed_fact for e in non_contra if e.finding_category in {"integration_challenges", "multiple_systems"}]
    manual_tasks = [e.excerpt for e in non_contra if e.finding_category in {"manual_work", "repetitive_operations"}]
    doc_signals = [e.excerpt for e in non_contra if e.finding_category == "document_processing"]
    hiring_signals = [e.excerpt for e in non_contra if e.finding_category == "operational_hiring"]

    now_iso = datetime.now(timezone.utc).isoformat()
    worth_investigating = score_result["fit_tier"] in {"strong_fit", "potential_fit"}

    if workflows and direct_ev:
        conclusion = (
            f"1) {company.name} ({company.insurance_category or company.industry}, {company.location or company.country}) "
            f"{(company.description or 'operates in US insurance.').strip()[:220]} "
            f"2) Observed workflow(s): {', '.join(workflows)}. "
            f"3) Direct evidence: {len(direct_ev)} direct item(s) and {len(indirect_ev)} indirect item(s) extracted from public sources. "
            f"4) RamAIn could potentially automate structured UI/document steps within {workflows[0]} (hypothesis; confirm manually). "
            f"5) Evidence confidence: {score_result['confidence']} (Research Score {score_result['score']}/100 — {score_result['fit_tier'].replace('_', ' ')}). "
            f"6) Worth investigating further: {'YES' if worth_investigating else 'REVIEW REQUIRED — verify manual workload first'}."
        )
    elif direct_ev:
        conclusion = (
            f"1) {company.name} ({company.insurance_category or company.industry}, {company.location or company.country}). "
            f"2) No named insurance workflow established yet; {len(direct_ev)} direct signal(s) captured ({', '.join(sorted({e.finding_category for e in direct_ev}))}). "
            f"3) Indirect signals: {len(indirect_ev)}. Verify exact operational workflow manually before outreach. "
            f"4) Potential RamAIn application requires confirming whether cited roles/systems involve repetitive UI work. "
            f"5) Evidence confidence: {score_result['confidence']} ({score_result['score']}/100 — {score_result['fit_tier'].replace('_', ' ')}). "
            f"6) Worth investigating further: {'YES' if worth_investigating else 'REVIEW REQUIRED — confirm specific workflow'}."
        )
    elif indirect_ev:
        conclusion = (
            f"1) {company.name} operates in {company.insurance_category or company.industry} ({company.location or company.country}). "
            f"2) Specific workflows: {', '.join(workflows) if workflows else 'No verified workflow established'}. "
            f"3) Evidence: {len(indirect_ev)} indirect signal(s) only; zero direct manual-process proof found. "
            f"4) Potential RamAIn fit remains a hypothesis requiring manual confirmation. "
            f"5) Confidence: {score_result['confidence']} ({score_result['score']}/100 — {score_result['fit_tier'].replace('_', ' ')}). "
            f"6) Worth investigating further: Possible opportunity requiring manual confirmation."
        )
    else:
        conclusion = (
            f"1) {company.name} ({company.insurance_category or company.industry}, {company.location or company.country}). "
            "2) No relevant operational workflow established from accessible public sources. "
            "3) No verified operational problem identified (insufficient public evidence). "
            "4) Cannot recommend a company-specific RamAIn automation use case without more evidence. "
            f"5) Confidence: none ({score_result['score']}/100 — {score_result['fit_tier'].replace('_', ' ')}). "
            "6) Worth investigating further: Hold pending additional public filings, ATS job descriptions, or manual verification."
        )

    profile: Dict[str, Any] = {
        "A_company_overview": {
            "name": company.name,
            "website": company.website or None,
            "location": company.location or company.country,
            "insurance_category": company.insurance_category,
            "business_model": company.business_type or company.sub_industry,
            "main_services": company.description,
            "scale_indicator": company.scale_indicator,
            "employee_count": company.employee_count,
            "discovery_source": company.discovery_source,
            "discovery_source_url": company.discovery_source_url,
            "external_id": company.external_id,
        },
        "B_operational_overview": {
            "what_company_does": company.description or "Not publicly described in accessible pages.",
            "relevant_departments": "Verify exact department owners (public sources rarely publish org charts).",
            "publicly_established_workflows": workflows,
            "workflow_status": (
                "Observed from public sources" if workflows else "No relevant workflow established"
            ),
        },
        "C_technology_overview": {
            "identified_platforms": platforms_found,
            "legacy_software_signals": legacy_signals,
            "integration_evidence": integration_signals,
            "unknown_technology_information": (
                "Core systems, API availability, MFA constraints, and desktop tools remain unconfirmed unless explicitly cited above."
            ),
        },
        "D_operational_problems_and_signals": {
            "manual_or_repetitive_tasks": manual_tasks[:6],
            "document_heavy_workflows": doc_signals[:6],
            "operational_hiring_signals": hiring_signals[:6],
            "contradictory_evidence": [e.excerpt for e in contra_ev[:4]],
            "summary": (
                "Public operational signals detected — verify manual effort directly."
                if non_contra
                else "No verified operational problem identified."
            ),
        },
        "E_automation_opportunities": [
            {
                "workflow_name": s.workflow_name or s.signal_category,
                "observed_workflow": s.process_summary,
                "evidence_linked": bool(s.evidence_id),
                "potential_operational_problem": s.possible_problem,
                "potential_ramain_application": s.ramain_use_case,
                "expected_benefit": s.expected_benefit,
                "feasibility": s.feasibility,
                "evidence_level": "HYPOTHESIS",
                "unknowns": s.missing_information,
            }
            for s in signal_rows
        ],
        "F_research_quality": {
            "usable_sources": len(sources),
            "direct_evidence_count": len(direct_ev),
            "indirect_evidence_count": len(indirect_ev),
            "hypotheses_count": len(signal_rows),
            "contradictory_count": len(contra_ev),
            "overall_confidence": score_result["confidence"],
            "missing_information": missing_info,
            "last_researched_at": now_iso,
        },
        "G_final_conclusion": {
            "text": conclusion,
            "worth_investigating": worth_investigating,
            "research_score": score_result["score"],
            "research_fit_tier": score_result["fit_tier"],
        },
    }
    return profile, conclusion
