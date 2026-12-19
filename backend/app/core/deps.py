"""FastAPI dependencies for authentication, team context, and RBAC."""

import uuid
from dataclasses import dataclass
from typing import Callable, Iterable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_supabase_token, decode_token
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
    """Authenticate Bearer JWT (local or Supabase) and resolve active user, team, and role."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization bearer token",
        )

    token = credentials.credentials
    is_supabase = False
    try:
        payload = decode_token(token)
    except jwt.PyJWTError:
        try:
            payload = decode_supabase_token(token)
            is_supabase = True
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired authentication token",
            ) from exc

    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing subject")

    user: User | None = None
    if is_supabase:
        result = await db.execute(select(User).where(User.supabase_uid == str(sub)))
        user = result.scalar_one_or_none()
    else:
        try:
            user_uuid = uuid.UUID(str(sub))
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject") from exc
        result = await db.execute(select(User).where(User.id == user_uuid))
        user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account not found or inactive")

    team_id_claim = payload.get("team_id")
    membership_stmt = select(TeamMember).where(TeamMember.user_id == user.id)
    if not is_supabase:
        if not team_id_claim:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing team context")
        try:
            membership_stmt = membership_stmt.where(TeamMember.team_id == uuid.UUID(str(team_id_claim)))
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid team context") from exc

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
