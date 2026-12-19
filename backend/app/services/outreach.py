"""Evidence-grounded AI-assisted Outreach Generator (manual-review-first)."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.company import Company, Evidence, OperationalSignal
from app.models.crm import Contact, Lead
from app.models.outreach import OutreachActivity, OutreachDraft


async def generate_outreach_draft(
    db: AsyncSession,
    team_id: uuid.UUID,
    company_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    contact_id: Optional[uuid.UUID] = None,
    signal_id: Optional[uuid.UUID] = None,
    custom_angle: Optional[str] = None,
) -> OutreachDraft:
    """Generate a personalized, evidence-backed outreach draft for human approval."""
    comp_res = await db.execute(select(Company).where(Company.id == company_id, Company.team_id == team_id))
    company = comp_res.scalar_one()

    lead_res = await db.execute(select(Lead).where(Lead.company_id == company_id, Lead.team_id == team_id))
    lead = lead_res.scalar_one_or_none()

    contact: Optional[Contact] = None
    if contact_id:
        c_res = await db.execute(select(Contact).where(Contact.id == contact_id, Contact.team_id == team_id))
        contact = c_res.scalar_one_or_none()
    elif lead and lead.primary_contact_id:
        c_res = await db.execute(select(Contact).where(Contact.id == lead.primary_contact_id))
        contact = c_res.scalar_one_or_none()
    else:
        c_res = await db.execute(
            select(Contact).where(
                Contact.company_id == company_id,
                Contact.team_id == team_id,
                Contact.is_deleted.is_(False),
            )
        )
        contact = c_res.scalars().first()

    signal: Optional[OperationalSignal] = None
    if signal_id:
        s_res = await db.execute(select(OperationalSignal).where(OperationalSignal.id == signal_id))
        signal = s_res.scalar_one_or_none()
    else:
        s_res = await db.execute(
            select(OperationalSignal)
            .where(OperationalSignal.company_id == company_id, OperationalSignal.team_id == team_id)
            .order_by(OperationalSignal.confidence_score.desc())
        )
        signal = s_res.scalars().first()

    ev_res = await db.execute(
        select(Evidence)
        .where(Evidence.company_id == company_id, Evidence.team_id == team_id)
        .order_by(Evidence.observed_at.desc())
        .limit(3)
    )
    evidences = list(ev_res.scalars().all())

    first_name = contact.full_name.split()[0] if contact else "there"
    role_label = contact.job_title if contact else "Operations Team"

    primary_excerpt = (
        evidences[0].excerpt[:180]
        if evidences
        else f"your team's operational workflows in {company.industry}"
    )
    problem_focus = (
        signal.possible_problem
        if signal
        else f"repetitive computer-based operations across {company.industry} systems"
    )
    use_case_focus = (
        signal.ramain_use_case
        if signal
        else "automating repetitive portal, document, and data-transfer workflows without replacing existing software"
    )

    angle_note = f" ({custom_angle})" if custom_angle else ""

    subject = f"{company.name}: automating repetitive {company.industry.lower()} workflows"
    email_body = (
        f"Hi {first_name},\n\n"
        f"I was reviewing {company.name}'s public materials and noticed: \"{primary_excerpt}\"\n\n"
        f"In {company.industry}, teams often run into bottlenecks when staff have to move data manually across portals, documents, or legacy software{angle_note}.\n\n"
        f"At RamAIn, we build AI employees that operate your existing software directly through the UI — clicking, typing, processing documents, and transferring records — without requiring APIs or system replacement.\n\n"
        f"If reducing manual operational workload is on your radar as {role_label}, would you be open to a brief 15-minute conversation to compare notes?\n\n"
        f"Best regards,\nRamAIn Growth Team"
    )

    linkedin_intro = (
        f"Hi {first_name} — noticed {company.name}'s focus around {company.industry} operations. "
        f"We help teams automate repetitive portal & document workflows directly inside existing software (no system replacement). Worth connecting?"
    )

    follow_up_body = (
        f"Hi {first_name},\n\n"
        f"Following up briefly on my note regarding {company.name}'s operational workflows. "
        f"Specifically, teams in {company.industry} use RamAIn for: {use_case_focus}\n\n"
        f"Happy to share a short walkthrough tailored to your current stack if helpful.\n\n"
        f"Best,\nRamAIn Growth Team"
    )

    generation_method = "template_evidence"
    settings = get_settings()
    if settings.openai_api_key:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={
                        "model": settings.openai_model,
                        "messages": [
                            {
                                "role": "user",
                                "content": (
                                    f"Rewrite this B2B outreach email to be concise (under 130 words), specific, non-spammy, "
                                    f"and strictly factual with zero fabricated ROI numbers.\n\n{email_body}"
                                ),
                            }
                        ],
                        "temperature": 0.3,
                    },
                )
                if resp.status_code == 200:
                    email_body = resp.json()["choices"][0]["message"]["content"].strip()
                    generation_method = "llm_assisted"
        except Exception:
            pass

    evidence_used: List[Dict[str, Any]] = [
        {
            "evidence_id": str(ev.id),
            "source_url": ev.source_url,
            "page_type": ev.page_type,
            "excerpt": ev.excerpt[:240],
        }
        for ev in evidences
    ]

    targeting_reason = (
        f"Targeted {company.name} ({company.industry}) for {role_label}. "
        f"Hypothesis: {problem_focus} Proposed RamAIn fit: {use_case_focus}"
    )

    now = datetime.now(timezone.utc)
    draft = OutreachDraft(
        team_id=team_id,
        company_id=company.id,
        lead_id=lead.id if lead else None,
        contact_id=contact.id if contact else None,
        created_by=actor_user_id,
        subject=subject,
        email_body=email_body,
        linkedin_intro=linkedin_intro,
        follow_up_body=follow_up_body,
        targeting_reason=targeting_reason,
        evidence_used=evidence_used,
        generation_method=generation_method,
        status="draft",
    )
    db.add(draft)
    await db.flush()

    if lead and lead.pipeline_stage in {"discovered", "research_completed", "qualified", "decision_maker_identified"}:
        lead.pipeline_stage = "outreach_drafted"

    db.add(
        OutreachActivity(
            team_id=team_id,
            draft_id=draft.id,
            lead_id=lead.id if lead else None,
            company_id=company.id,
            contact_id=contact.id if contact else None,
            actor_user_id=actor_user_id,
            activity_type="draft_generated",
            channel="email",
            summary=f"Generated outreach draft '{subject}' grounded in {len(evidence_used)} evidence item(s).",
            occurred_at=now,
        )
    )
    await db.flush()
    return draft
