"""Authentication, password hashing, JWT verification, and HMAC helpers."""

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import bcrypt
import jwt

from app.core.config import get_settings


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(
    subject: str,
    email: str,
    team_id: Optional[str] = None,
    role: str = "admin",
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Create a signed HS256 JWT access token."""
    settings = get_settings()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    payload: Dict[str, Any] = {
        "sub": subject,
        "email": email,
        "team_id": team_id,
        "role": role,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "iss": "ramain-growth-engine",
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_token(token: str) -> Dict[str, Any]:
    """Verify and decode a locally signed HS256 JWT (strict issuer check)."""
    settings = get_settings()
    return jwt.decode(
        token,
        settings.secret_key,
        algorithms=["HS256"],
        issuer="ramain-growth-engine",
        options={"verify_aud": False, "require": ["sub", "exp", "iat"]},
    )


def decode_supabase_token(token: str) -> Dict[str, Any]:
    """Verify and decode a Supabase Auth JWT using SUPABASE_JWT_SECRET."""
    settings = get_settings()
    if not settings.supabase_jwt_secret:
        raise jwt.InvalidTokenError("Supabase JWT verification is not configured on the server")
    return jwt.decode(
        token,
        settings.supabase_jwt_secret,
        algorithms=["HS256"],
        options={"verify_aud": False, "require": ["sub", "exp"]},
    )


def sign_webhook_payload(payload_bytes: bytes, secret: str) -> str:
    """Generate an HMAC-SHA256 hex signature for outbound webhooks."""
    return hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()


def verify_webhook_signature(payload_bytes: bytes, signature: str, secret: str) -> bool:
    """Constant-time verification of an inbound HMAC-SHA256 signature."""
    if not secret or not signature:
        return False
    expected = sign_webhook_payload(payload_bytes, secret)
    clean_sig = signature.removeprefix("sha256=").strip()
    return hmac.compare_digest(expected, clean_sig)
