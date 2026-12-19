"""Real-data Analytics Dashboard, Acquisition Reports, and CSV Exports."""

import csv
import io
from collections import defaultdict
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_context
from app.db.session import get_db
from app.models.company import Company
from app.models.crm import Contact, Lead
from app.models.outreach import OutreachActivity, OutreachDraft
from app.schemas.integrations import DashboardMetricsResponse

router = APIRouter(tags=["Analytics & Reports"])


@router.get("/analytics/dashboard", response_model=DashboardMetricsResponse)
async def get_dashboard_metrics(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    """Compute all dashboard metrics directly from real team database records."""
    team_id = ctx.team.id

    companies = list(
        (
            await db.execute(
                select(Company).where(Company.team_id == team_id, Company.is_deleted.is_(False))
            )
        ).scalars().all()
    )
    leads = list(
        (
            await db.execute(
                select(Lead).where(Lead.team_id == team_id, Lead.is_deleted.is_(False))
            )
        ).scalars().all()
    )
    contacts_count = int(
        (
            await db.execute(
                select(func.count(Contact.id)).where(Contact.team_id == team_id, Contact.is_deleted.is_(False))
            )
        ).scalar()
        or 0
    )
    drafts = list(
        (await db.execute(select(OutreachDraft).where(OutreachDraft.team_id == team_id))).scalars().all()
    )

    total_companies = len(companies)
    qualified_stages = {
        "qualified",
        "decision_maker_identified",
        "outreach_drafted",
        "outreach_approved",
        "contacted",
        "replied",
        "meeting_scheduled",
        "opportunity",
        "won",
    }
    qualified_leads = sum(1 for l in leads if l.pipeline_stage in qualified_stages or l.is_human_approved)
    high_priority = sum(1 for l in leads if l.priority == "high")

    outreach_drafts = len(drafts)
    emails_sent = sum(1 for d in drafts if d.status in {"sent_manual", "replied"})
    replies = sum(1 for d in drafts if d.status == "replied")
    positive_replies = sum(1 for d in drafts if d.status == "replied" and d.reply_sentiment == "positive")
    meetings = sum(1 for l in leads if l.pipeline_stage in {"meeting_scheduled", "opportunity", "won"})
    opportunities = sum(1 for l in leads if l.pipeline_stage in {"opportunity", "won"})
    won_customers = sum(1 for l in leads if l.pipeline_stage == "won")

    # Lead generation over time (by discovery date)
    by_date: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"date": "", "discovered": 0, "qualified": 0})
    qualified_company_ids = {l.company_id for l in leads if l.pipeline_stage in qualified_stages}
    for comp in companies:
        day = comp.discovered_at.strftime("%Y-%m-%d")
        by_date[day]["date"] = day
        by_date[day]["discovered"] += 1
        if comp.id in qualified_company_ids:
            by_date[day]["qualified"] += 1
    lead_gen_series = [by_date[k] for k in sorted(by_date.keys())]

    # Qualification funnel
    funnel = [
        {"stage": "Discovered", "count": total_companies},
        {"stage": "Researched", "count": sum(1 for c in companies if c.research_status == "completed")},
        {"stage": "Qualified", "count": qualified_leads},
        {"stage": "Contacted", "count": emails_sent},
        {"stage": "Replied", "count": replies},
        {"stage": "Meetings", "count": meetings},
        {"stage": "Won", "count": won_customers},
    ]

    # Outreach performance breakdown
    outreach_perf = [
        {"metric": "Drafts", "count": outreach_drafts},
        {"metric": "Approved", "count": sum(1 for d in drafts if d.status in {"approved", "sent_manual", "replied"})},
        {"metric": "Sent", "count": emails_sent},
        {"metric": "Replies", "count": replies},
        {"metric": "Positive", "count": positive_replies},
    ]

    # Industry distribution
    ind_counts: Dict[str, int] = defaultdict(int)
    for c in companies:
        ind_counts[c.industry] += 1
    industry_dist = [{"industry": k, "count": v} for k, v in sorted(ind_counts.items(), key=lambda kv: -kv[1])]

    def pct(num: int, den: int) -> float:
        return round((num / den) * 100, 1) if den > 0 else 0.0

    conversion_rates = {
        "research_to_qualified_pct": pct(qualified_leads, total_companies),
        "sent_to_reply_pct": pct(replies, emails_sent),
        "reply_to_meeting_pct": pct(meetings, replies),
        "meeting_to_won_pct": pct(won_customers, meetings),
    }

    return DashboardMetricsResponse(
        total_companies=total_companies,
        qualified_leads=qualified_leads,
        high_priority_prospects=high_priority,
        decision_makers_identified=contacts_count,
        outreach_drafts=outreach_drafts,
        emails_sent=emails_sent,
        replies=replies,
        positive_replies=positive_replies,
        meetings=meetings,
        opportunities=opportunities,
        won_customers=won_customers,
        lead_generation_over_time=lead_gen_series,
        qualification_funnel=funnel,
        outreach_performance=outreach_perf,
        industry_distribution=industry_dist,
        conversion_rates=conversion_rates,
    )


@router.get("/reports/summary")
async def get_reports_summary(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    """Detailed source, industry, and outreach conversion breakdown for Reports page."""
    team_id = ctx.team.id
    rows = (
        await db.execute(
            select(Company, Lead)
            .outerjoin(Lead, Lead.company_id == Company.id)
            .where(Company.team_id == team_id, Company.is_deleted.is_(False))
        )
    ).all()

    by_source: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"source": "", "companies": 0, "qualified": 0, "avg_score": 0, "_scores": []}
    )
    by_industry: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"industry": "", "companies": 0, "qualified": 0, "meetings": 0, "won": 0}
    )

    for comp, lead in rows:
        src = comp.discovery_source
        by_source[src]["source"] = src
        by_source[src]["companies"] += 1
        if lead:
            by_source[src]["_scores"].append(lead.current_score)
            if lead.current_score >= 50 or lead.is_human_approved:
                by_source[src]["qualified"] += 1

        ind = comp.industry
        by_industry[ind]["industry"] = ind
        by_industry[ind]["companies"] += 1
        if lead:
            if lead.current_score >= 50 or lead.is_human_approved:
                by_industry[ind]["qualified"] += 1
            if lead.pipeline_stage in {"meeting_scheduled", "opportunity", "won"}:
                by_industry[ind]["meetings"] += 1
            if lead.pipeline_stage == "won":
                by_industry[ind]["won"] += 1

    source_perf: List[Dict[str, Any]] = []
    for item in by_source.values():
        scores = item.pop("_scores")
        item["avg_score"] = round(sum(scores) / len(scores), 1) if scores else 0
        source_perf.append(item)

    return {
        "source_performance": source_perf,
        "industry_performance": list(by_industry.values()),
    }


@router.get("/reports/export/leads.csv")
async def export_leads_csv(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(Lead, Company)
            .join(Company, Company.id == Lead.company_id)
            .where(Lead.team_id == ctx.team.id, Lead.is_deleted.is_(False), Company.is_deleted.is_(False))
            .order_by(Lead.current_score.desc())
        )
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "company_name",
            "domain",
            "industry",
            "country",
            "discovery_source",
            "research_status",
            "pipeline_stage",
            "score",
            "priority",
            "human_approved",
            "disqualification_reason",
        ]
    )
    for lead, comp in rows:
        writer.writerow(
            [
                comp.name,
                comp.domain,
                comp.industry,
                comp.country,
                comp.discovery_source,
                comp.research_status,
                lead.pipeline_stage,
                lead.current_score,
                lead.priority,
                lead.is_human_approved,
                lead.disqualification_reason or "",
            ]
        )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=ramain_leads_report.csv"},
    )


@router.get("/reports/export/outreach.csv")
async def export_outreach_csv(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(OutreachDraft, Company.name)
            .join(Company, Company.id == OutreachDraft.company_id)
            .where(OutreachDraft.team_id == ctx.team.id)
            .order_by(OutreachDraft.created_at.desc())
        )
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["company", "subject", "status", "reply_sentiment", "generation_method", "sent_at", "created_at"])
    for draft, comp_name in rows:
        writer.writerow(
            [
                comp_name,
                draft.subject,
                draft.status,
                draft.reply_sentiment or "",
                draft.generation_method,
                draft.sent_at.isoformat() if draft.sent_at else "",
                draft.created_at.isoformat(),
            ]
        )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=ramain_outreach_report.csv"},
    )
