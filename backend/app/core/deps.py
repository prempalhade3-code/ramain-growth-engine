"""FastAPI dependencies for authentication, team context, and RBAC."""

import uuid
from dataclasses import dataclass
from typing import Callable, Iterable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token
from app.db.session import get_db
from app.models.auth import Team, TeamMember, User

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthContext:
    user: User
    team: Team
    role: str


async def get_current_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> AuthContext:
    """Authenticate Bearer JWT and resolve active user, team, and role."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization bearer token",
        )

    try:
        payload = decode_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc

    sub = payload.get("sub")
    email = payload.get("email")
    if not sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing subject")

    user: User | None = None
    try:
        user_uuid = uuid.UUID(str(sub))
        result = await db.execute(select(User).where(User.id == user_uuid))
        user = result.scalar_one_or_none()
    except ValueError:
        user = None

    if user is None and sub:
        result = await db.execute(select(User).where(User.supabase_uid == str(sub)))
        user = result.scalar_one_or_none()

    if user is None and email:
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account not found or inactive")

    team_id_claim = payload.get("team_id")
    membership_stmt = select(TeamMember).where(TeamMember.user_id == user.id)
    if team_id_claim:
        try:
            membership_stmt = membership_stmt.where(TeamMember.team_id == uuid.UUID(str(team_id_claim)))
        except ValueError:
            pass

    membership_res = await db.execute(membership_stmt.limit(1))
    membership = membership_res.scalar_one_or_none()
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User has no active team membership")

    team_res = await db.execute(select(Team).where(Team.id == membership.team_id))
    team = team_res.scalar_one_or_none()
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found")

    return AuthContext(user=user, team=team, role=membership.role)


def require_roles(allowed_roles: Iterable[str]) -> Callable[..., AuthContext]:
    """Dependency factory enforcing RBAC role membership."""
    allowed = set(allowed_roles)

    async def _guard(ctx: AuthContext = Depends(get_current_context)) -> AuthContext:
        if ctx.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Required role: {', '.join(sorted(allowed))}",
            )
        return ctx

    return _guard
