"""Authorized email provider adapter (none | mock | gmail | smtp) with strict safety gates."""

from __future__ import annotations

import hashlib
import smtplib
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Optional

from app.core.config import get_settings


@dataclass
class SendResult:
    success: bool
    provider: str
    message_id: Optional[str] = None
    thread_id: Optional[str] = None
    delivery_status: str = "failed"
    is_mock: bool = False
    error: Optional[str] = None


def get_email_provider_status() -> dict:
    """Return non-secret configuration status for the email provider."""
    settings = get_settings()
    prov = (settings.email_provider or "none").lower().strip()
    configured = False
    missing: list[str] = []

    if prov == "mock":
        configured = True
    elif prov == "gmail":
        if settings.gmail_oauth_client_id and settings.gmail_oauth_client_secret and settings.gmail_oauth_refresh_token:
            configured = True
        else:
            missing = ["GMAIL_OAUTH_CLIENT_ID", "GMAIL_OAUTH_CLIENT_SECRET", "GMAIL_OAUTH_REFRESH_TOKEN"]
    elif prov == "smtp":
        if settings.smtp_host and settings.smtp_username and settings.smtp_password:
            configured = True
        else:
            missing = ["SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD"]
    else:
        missing = ["EMAIL_PROVIDER (mock | gmail | smtp)"]

    return {
        "provider": prov,
        "configured": configured,
        "from_address": settings.email_from_address,
        "missing_credentials": missing,
        "is_mock": prov == "mock",
    }


async def send_authorized_email(
    recipient_email: str,
    subject: str,
    body: str,
    draft_id: str,
    force_mock: bool = False,
) -> SendResult:
    """Send an email ONLY through an explicitly configured authorized provider (or mock)."""
    settings = get_settings()
    provider = "mock" if force_mock else (settings.email_provider or "none").lower().strip()

    if provider == "mock":
        seed = f"{draft_id}:{recipient_email}:{datetime.now(timezone.utc).isoformat()}"
        digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
        return SendResult(
            success=True,
            provider="mock",
            message_id=f"mock-msg-{digest}",
            thread_id=f"mock-thr-{digest[:10]}",
            delivery_status="mock_sent",
            is_mock=True,
        )

    if provider == "none":
        return SendResult(
            success=False,
            provider="none",
            delivery_status="blocked_unconfigured",
            error="No authorized email provider is configured (EMAIL_PROVIDER=none). Use mock send for testing or configure Gmail/SMTP credentials.",
        )

    if provider == "gmail":
        if not (settings.gmail_oauth_client_id and settings.gmail_oauth_client_secret and settings.gmail_oauth_refresh_token):
            return SendResult(
                success=False,
                provider="gmail",
                delivery_status="blocked_credentials",
                error="Gmail OAuth credentials are missing.",
            )
        return SendResult(
            success=False,
            provider="gmail",
            delivery_status="live_not_implemented_without_credentials",
            error="Gmail OAuth live transport requires active verified OAuth tokens in production.",
        )

    if provider == "smtp":
        if not (settings.smtp_host and settings.smtp_username and settings.smtp_password):
            return SendResult(
                success=False,
                provider="smtp",
                delivery_status="blocked_credentials",
                error="SMTP credentials are incomplete.",
            )
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = f"{settings.email_from_name} <{settings.email_from_address}>"
            msg["To"] = recipient_email
            msg.set_content(body)
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                if settings.smtp_use_tls:
                    server.starttls()
                server.login(settings.smtp_username, settings.smtp_password)
                server.send_message(msg)
            digest = hashlib.sha256(f"{draft_id}:{recipient_email}".encode("utf-8")).hexdigest()[:16]
            return SendResult(
                success=True,
                provider="smtp",
                message_id=f"smtp-{digest}",
                thread_id=f"smtp-thr-{digest[:10]}",
                delivery_status="sent",
                is_mock=False,
            )
        except Exception as exc:
            return SendResult(
                success=False,
                provider="smtp",
                delivery_status="error",
                error=str(exc),
            )

    return SendResult(
        success=False,
        provider=provider,
        delivery_status="error",
        error=f"Unsupported email provider: {provider}",
    )
