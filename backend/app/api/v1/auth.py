"""Authentication, team RBAC, ICP configuration, and notification preference routes."""

import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import List

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_context, require_roles
from app.core.rate_limit import auth_rate_limiter
from app.core.security import (
    create_access_token,
    decode_supabase_token,
    hash_password,
    verify_password,
)
from app.db.session import get_db
from app.models.auth import ICPProfile, ScoringConfig, Team, TeamMember, User
from app.models.system import Notification
from app.schemas.auth import (
    ICPProfileSchema,
    InviteMemberRequest,
    LoginRequest,
    NotificationPrefsSchema,
    RegisterRequest,
    ScoringConfigSchema,
    SupabaseExchangeRequest,
    TeamMemberResponse,
    TokenResponse,
    UpdateMemberRoleRequest,
    UserResponse,
)
from app.services.bootstrap import bootstrap_team_defaults

router = APIRouter(prefix="/auth", tags=["Authentication & Settings"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "ramain-team"
    return f"{base}-{uuid.uuid4().hex[:6]}"


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, request: Request, db: AsyncSession = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    auth_rate_limiter.check(f"register:{client_ip}")

    existing = await db.execute(select(User).where(User.email == payload.email.lower()))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=400, detail="An account with this email already exists")

    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        job_title=payload.job_title,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    await db.flush()

    team = Team(
        name=payload.team_name or "RamAIn GTM Team",
        slug=_slugify(payload.team_name or "ramain-gtm"),
        notification_prefs={
            "notify_on_qualified": True,
            "notify_on_reply": True,
            "notify_on_follow_up_due": True,
            "notify_on_integration_error": True,
        },
    )
    db.add(team)
    await db.flush()

    db.add(TeamMember(team_id=team.id, user_id=user.id, role="admin"))
    await bootstrap_team_defaults(db, team.id)
    await db.commit()

    token = create_access_token(str(user.id), user.email, str(team.id), "admin")
    return TokenResponse(
        access_token=token,
        user=UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            job_title=user.job_title,
            is_active=user.is_active,
            role="admin",
            team_id=team.id,
            team_name=team.name,
        ),
    )


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    auth_rate_limiter.check(f"login:{client_ip}")

    res = await db.execute(select(User).where(User.email == payload.email.lower()))
    user = res.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash or ""):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")

    mem_res = await db.execute(select(TeamMember).where(TeamMember.user_id == user.id).limit(1))
    membership = mem_res.scalar_one_or_none()
    if membership is None:
        raise HTTPException(status_code=403, detail="User is not assigned to any team")

    team_res = await db.execute(select(Team).where(Team.id == membership.team_id))
    team = team_res.scalar_one()

    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()

    token = create_access_token(str(user.id), user.email, str(team.id), membership.role)
    return TokenResponse(
        access_token=token,
        user=UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            job_title=user.job_title,
            is_active=user.is_active,
            role=membership.role,
            team_id=team.id,
            team_name=team.name,
        ),
    )


@router.post("/supabase/exchange", response_model=TokenResponse)
async def exchange_supabase_token(
    payload: SupabaseExchangeRequest,
    db: AsyncSession = Depends(get_db),
):
    """Verify a Supabase Auth JWT and provision/return local User + Team session."""
    try:
        claims = decode_supabase_token(payload.access_token)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid Supabase JWT") from exc

    supabase_uid = str(claims.get("sub", ""))
    email = str(claims.get("email", "")).lower()
    if not supabase_uid or not email:
        raise HTTPException(status_code=400, detail="Supabase token missing sub or email")

    # Match strictly by supabase_uid first to prevent account takeover via unverified email claims
    res = await db.execute(select(User).where(User.supabase_uid == supabase_uid))
    user = res.scalar_one_or_none()

    if user is None:
        email_conflict = await db.execute(select(User).where(User.email == email))
        existing_local = email_conflict.scalar_one_or_none()
        if existing_local is not None:
            app_meta = claims.get("app_metadata") or {}
            email_confirmed = bool(
                claims.get("email_verified") or app_meta.get("provider") in {"google", "github"}
            )
            if not email_confirmed:
                raise HTTPException(
                    status_code=403,
                    detail="Cannot link unverified Supabase email to an existing local account",
                )
            user = existing_local
            user.supabase_uid = supabase_uid

    if user is None:
        user = User(
            email=email,
            full_name=payload.full_name or email.split("@")[0].title(),
            supabase_uid=supabase_uid,
            last_login_at=datetime.now(timezone.utc),
        )
        db.add(user)
        await db.flush()
        team = Team(name=payload.team_name or "RamAIn GTM Team", slug=_slugify("ramain-gtm"))
        db.add(team)
        await db.flush()
        membership = TeamMember(team_id=team.id, user_id=user.id, role="admin")
        db.add(membership)
        await bootstrap_team_defaults(db, team.id)
    else:
        if not user.supabase_uid:
            user.supabase_uid = supabase_uid
        user.last_login_at = datetime.now(timezone.utc)
        mem_res = await db.execute(select(TeamMember).where(TeamMember.user_id == user.id).limit(1))
        membership = mem_res.scalar_one()
        team_res = await db.execute(select(Team).where(Team.id == membership.team_id))
        team = team_res.scalar_one()

    await db.commit()
    token = create_access_token(str(user.id), user.email, str(team.id), membership.role)
    return TokenResponse(
        access_token=token,
        user=UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            job_title=user.job_title,
            is_active=user.is_active,
            role=membership.role,
            team_id=team.id,
            team_name=team.name,
        ),
    )


@router.get("/me", response_model=UserResponse)
async def me(ctx: AuthContext = Depends(get_current_context)):
    return UserResponse(
        id=ctx.user.id,
        email=ctx.user.email,
        full_name=ctx.user.full_name,
        job_title=ctx.user.job_title,
        is_active=ctx.user.is_active,
        role=ctx.role,
        team_id=ctx.team.id,
        team_name=ctx.team.name,
    )


@router.get("/team/members", response_model=List[TeamMemberResponse])
async def list_team_members(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(TeamMember, User)
        .join(User, User.id == TeamMember.user_id)
        .where(TeamMember.team_id == ctx.team.id)
    )
    return [
        TeamMemberResponse(
            id=tm.id,
            user_id=u.id,
            email=u.email,
            full_name=u.full_name,
            job_title=u.job_title,
            role=tm.role,
            created_at=tm.created_at,
        )
        for tm, u in res.all()
    ]


@router.post("/team/invite", response_model=TeamMemberResponse, status_code=201)
async def invite_team_member(
    payload: InviteMemberRequest,
    ctx: AuthContext = Depends(require_roles(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    existing_user_res = await db.execute(select(User).where(User.email == payload.email.lower()))
    user = existing_user_res.scalar_one_or_none()
    if user is not None:
        # Prevent cross-tenant account hijacking: reject attaching an existing account from another team
        other_tm = await db.execute(select(TeamMember).where(TeamMember.user_id == user.id))
        memberships = list(other_tm.scalars().all())
        if any(m.team_id == ctx.team.id for m in memberships):
            raise HTTPException(status_code=400, detail="User is already a member of this team")
        raise HTTPException(
            status_code=409,
            detail="An account with this email already belongs to another workspace and cannot be silently attached.",
        )

    generated_password = payload.password if payload.password and payload.password != "ChangeMe123!" else secrets.token_urlsafe(16)
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(generated_password),
    )
    db.add(user)
    await db.flush()

    tm = TeamMember(team_id=ctx.team.id, user_id=user.id, role=payload.role)
    db.add(tm)
    await db.commit()
    await db.refresh(tm)
    return TeamMemberResponse(
        id=tm.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        job_title=user.job_title,
        role=tm.role,
        created_at=tm.created_at,
    )


@router.patch("/team/members/{member_id}/role", response_model=TeamMemberResponse)
async def update_member_role(
    member_id: uuid.UUID,
    payload: UpdateMemberRoleRequest,
    ctx: AuthContext = Depends(require_roles(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(TeamMember, User)
        .join(User, User.id == TeamMember.user_id)
        .where(TeamMember.id == member_id, TeamMember.team_id == ctx.team.id)
    )
    row = res.first()
    if row is None:
        raise HTTPException(status_code=404, detail="Team member not found")
    tm, user = row
    tm.role = payload.role
    await db.commit()
    return TeamMemberResponse(
        id=tm.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        job_title=user.job_title,
        role=tm.role,
        created_at=tm.created_at,
    )


@router.get("/icp", response_model=ICPProfileSchema)
async def get_icp(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(ICPProfile).where(ICPProfile.team_id == ctx.team.id).limit(1))
    icp = res.scalar_one_or_none()
    if icp is None:
        await bootstrap_team_defaults(db, ctx.team.id)
        await db.commit()
        res = await db.execute(select(ICPProfile).where(ICPProfile.team_id == ctx.team.id).limit(1))
        icp = res.scalar_one()
    return icp


@router.put("/icp", response_model=ICPProfileSchema)
async def update_icp(
    payload: ICPProfileSchema,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead"])),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(ICPProfile).where(ICPProfile.team_id == ctx.team.id).limit(1))
    icp = res.scalar_one_or_none()
    if icp is None:
        icp = ICPProfile(team_id=ctx.team.id, name=payload.name)
        db.add(icp)
    icp.name = payload.name
    icp.target_countries = payload.target_countries
    icp.target_industries = payload.target_industries
    icp.target_company_sizes = payload.target_company_sizes
    icp.target_workflows = payload.target_workflows
    icp.target_titles = payload.target_titles
    icp.keywords = payload.keywords
    icp.notes = payload.notes
    await db.commit()
    await db.refresh(icp)
    return icp


@router.get("/scoring-config", response_model=ScoringConfigSchema)
async def get_scoring_config(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(ScoringConfig).where(ScoringConfig.team_id == ctx.team.id))
    cfg = res.scalar_one_or_none()
    if cfg is None:
        cfg = ScoringConfig(team_id=ctx.team.id)
        db.add(cfg)
        await db.commit()
        await db.refresh(cfg)
    return cfg


@router.put("/scoring-config", response_model=ScoringConfigSchema)
async def update_scoring_config(
    payload: ScoringConfigSchema,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead"])),
    db: AsyncSession = Depends(get_db),
):
    total = (
        payload.weight_repetitive_workflows
        + payload.weight_multiple_systems
        + payload.weight_operational_hiring
        + payload.weight_industry_relevance
        + payload.weight_workflow_volume
        + payload.weight_decision_maker
    )
    if total != 100:
        raise HTTPException(status_code=400, detail=f"Scoring weights must sum to 100 (got {total})")
    if payload.medium_priority_threshold >= payload.high_priority_threshold:
        raise HTTPException(status_code=400, detail="Medium threshold must be lower than High threshold")

    res = await db.execute(select(ScoringConfig).where(ScoringConfig.team_id == ctx.team.id))
    cfg = res.scalar_one_or_none()
    if cfg is None:
        cfg = ScoringConfig(team_id=ctx.team.id)
        db.add(cfg)

    for field_name, value in payload.model_dump().items():
        setattr(cfg, field_name, value)
    await db.commit()
    await db.refresh(cfg)
    return cfg


@router.get("/notifications/prefs", response_model=NotificationPrefsSchema)
async def get_notification_prefs(ctx: AuthContext = Depends(get_current_context)):
    prefs = ctx.team.notification_prefs or {}
    return NotificationPrefsSchema(
        notification_email=ctx.team.notification_email,
        notify_on_qualified=prefs.get("notify_on_qualified", True),
        notify_on_reply=prefs.get("notify_on_reply", True),
        notify_on_follow_up_due=prefs.get("notify_on_follow_up_due", True),
        notify_on_integration_error=prefs.get("notify_on_integration_error", True),
    )


@router.put("/notifications/prefs", response_model=NotificationPrefsSchema)
async def update_notification_prefs(
    payload: NotificationPrefsSchema,
    ctx: AuthContext = Depends(require_roles(["admin", "growth_lead"])),
    db: AsyncSession = Depends(get_db),
):
    ctx.team.notification_email = payload.notification_email
    ctx.team.notification_prefs = {
        "notify_on_qualified": payload.notify_on_qualified,
        "notify_on_reply": payload.notify_on_reply,
        "notify_on_follow_up_due": payload.notify_on_follow_up_due,
        "notify_on_integration_error": payload.notify_on_integration_error,
    }
    await db.commit()
    return payload


@router.get("/notifications")
async def list_notifications(
    ctx: AuthContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Notification)
        .where(Notification.team_id == ctx.team.id)
        .order_by(Notification.created_at.desc())
        .limit(30)
    )
    items = res.scalars().all()
    return [
        {
            "id": str(n.id),
            "title": n.title,
            "message": n.message,
            "category": n.category,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat(),
        }
        for n in items
    ]
