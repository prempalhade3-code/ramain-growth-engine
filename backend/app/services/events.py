"""Unified workflow event dispatcher, audit logger, and PostHog telemetry helper."""

import uuid
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.n8n.adapter import N8NAdapter
from app.integrations.posthog.adapter import PostHogAdapter
from app.models.system import AuditLog, Integration, Notification, WorkflowRun


async def emit_lifecycle_event(
    db: AsyncSession,
    team_id: uuid.UUID,
    event_name: str,
    entity_type: str,
    entity_id: str,
    payload: Dict[str, Any],
    actor_user_id: Optional[uuid.UUID] = None,
    notify_title: Optional[str] = None,
    notify_message: Optional[str] = None,
) -> None:
    """Record audit log, optional in-app notification, n8n webhook run, and PostHog event."""
    db.add(
        AuditLog(
            team_id=team_id,
            actor_user_id=actor_user_id,
            action=event_name,
            entity_type=entity_type,
            entity_id=entity_id,
            details=payload,
        )
    )

    if notify_title and notify_message:
        db.add(
            Notification(
                team_id=team_id,
                title=notify_title,
                message=notify_message,
                category=event_name,
            )
        )

    # Check if n8n integration is enabled for this team
    n8n_res = await db.execute(
        select(Integration).where(Integration.team_id == team_id, Integration.provider == "n8n")
    )
    n8n_row = n8n_res.scalar_one_or_none()
    n8n = N8NAdapter(
        webhook_base_url=(n8n_row.config.get("webhook_base_url") if n8n_row and n8n_row.config.get("webhook_base_url") else None)
    )

    if n8n_row and n8n_row.is_enabled and n8n.webhook_base_url:
        res = await n8n.dispatch_event(event_name, payload)
        db.add(
            WorkflowRun(
                team_id=team_id,
                event_name=event_name,
                provider="n8n",
                entity_type=entity_type,
                entity_id=entity_id,
                status="succeeded" if res.ok else "failed",
                payload=payload,
                response_code=(res.data or {}).get("status_code") if isinstance(res.data, dict) else None,
                error_message=None if res.ok else res.message,
            )
        )
    else:
        db.add(
            WorkflowRun(
                team_id=team_id,
                event_name=event_name,
                provider="n8n",
                entity_type=entity_type,
                entity_id=entity_id,
                status="skipped",
                payload=payload,
                error_message="n8n webhook not enabled or URL unset",
            )
        )

    # PostHog (PII-free)
    ph = PostHogAdapter()
    if ph.api_key:
        await ph.track(
            distinct_id=str(actor_user_id or team_id),
            event=event_name,
            properties={"team_id": str(team_id), "entity_type": entity_type, **payload},
        )

    await db.flush()
