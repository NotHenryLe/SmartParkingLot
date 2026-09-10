"""Users, audit log, alerts and settings.

Grouped in one module because each is a handful of thin handlers over one table;
splitting them into four files would add navigation without adding structure.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query, Request, status
from sp_schemas import VehicleClass
from sp_schemas.api import (
    AlertOut,
    AuditOut,
    FeePolicyIn,
    FeePolicyOut,
    FeeQuote,
    Message,
    Page,
    RetentionSettings,
    ThresholdSettings,
    UserCreate,
    UserOut,
    UserPatch,
)
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ...config import settings as app_settings
from ...core.security import hash_password
from ...models import Alert, AuditLog, FeePolicy, User
from ...services.fee import compute_fee
from ...services.session_engine import get_active_policy
from ..deps import CurrentUser, DbSession, RequireAdmin, RequireOperator, audit

router = APIRouter(prefix="/api/v1", tags=["admin"])


# ---------------------------------------------------------------------------
# Users (FR-8.10)
# ---------------------------------------------------------------------------
@router.get("/users", response_model=list[UserOut])
async def list_users(session: DbSession, user: RequireAdmin) -> list[UserOut]:
    rows = (await session.execute(select(User).order_by(User.username))).scalars().all()
    return [UserOut.model_validate(row) for row in rows]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreate, session: DbSession, user: RequireAdmin, request: Request
) -> UserOut:
    new_user = User(
        username=body.username, password_hash=hash_password(body.password), role=body.role
    )
    session.add(new_user)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"User {body.username} already exists")
    # The password is deliberately absent from the audit detail.
    await audit(
        session, user, "user.create", "user", new_user.id,
        {"username": body.username, "role": body.role.value}, request,
    )
    await session.commit()
    return UserOut.model_validate(new_user)


@router.patch("/users/{user_id}", response_model=UserOut)
async def patch_user(
    user_id: int,
    body: UserPatch,
    session: DbSession,
    user: RequireAdmin,
    request: Request,
) -> UserOut:
    target = await session.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    detail: dict = {}
    if body.password is not None:
        target.password_hash = hash_password(body.password)
        detail["password"] = "changed"
    if body.role is not None:
        detail["role"] = [str(target.role), body.role.value]
        target.role = body.role
    if body.is_active is not None:
        if target.id == user.id and body.is_active is False:
            # Locking yourself out is recoverable only from a shell, so refuse.
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot disable your own account")
        detail["is_active"] = [target.is_active, body.is_active]
        target.is_active = body.is_active

    await audit(session, user, "user.patch", "user", user_id, detail, request)
    await session.commit()
    return UserOut.model_validate(target)


# ---------------------------------------------------------------------------
# Audit log (FR-8.11)
# ---------------------------------------------------------------------------
@router.get("/audit", response_model=Page[AuditOut])
async def list_audit(
    session: DbSession,
    user: RequireAdmin,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    user_id: int | None = Query(default=None, alias="user"),
    action: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=500),
) -> Page[AuditOut]:
    filters = []
    if from_:
        filters.append(AuditLog.ts >= from_)
    if to:
        filters.append(AuditLog.ts <= to)
    if user_id:
        filters.append(AuditLog.user_id == user_id)
    if action:
        filters.append(AuditLog.action.ilike(f"{action}%"))

    total = (
        await session.execute(select(func.count()).select_from(AuditLog).where(*filters))
    ).scalar_one()
    rows = (
        await session.execute(
            select(AuditLog, User.username)
            .join(User, User.id == AuditLog.user_id, isouter=True)
            .where(*filters)
            .order_by(AuditLog.ts.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    items = []
    for row, username in rows:
        item = AuditOut.model_validate(row)
        item.username = username
        items.append(item)
    return Page[AuditOut](items=items, total=total, page=page, page_size=page_size)


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------
@router.get("/alerts", response_model=Page[AlertOut])
async def list_alerts(
    session: DbSession,
    user: CurrentUser,
    unacknowledged_only: bool = True,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=500),
) -> Page[AlertOut]:
    filters = []
    if unacknowledged_only:
        filters.append(Alert.acknowledged_at.is_(None))
    total = (
        await session.execute(select(func.count()).select_from(Alert).where(*filters))
    ).scalar_one()
    rows = (
        await session.execute(
            select(Alert)
            .where(*filters)
            .order_by(Alert.ts.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return Page[AlertOut](
        items=[AlertOut.model_validate(row) for row in rows],
        total=total, page=page, page_size=page_size,
    )


@router.post("/alerts/{alert_id}/ack", response_model=AlertOut)
async def acknowledge_alert(
    alert_id: int, session: DbSession, user: RequireOperator, request: Request
) -> AlertOut:
    alert = await session.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found")
    alert.acknowledged_by = user.id
    alert.acknowledged_at = datetime.now(timezone.utc)
    await audit(session, user, "alert.ack", "alert", alert_id, None, request)
    await session.commit()
    return AlertOut.model_validate(alert)


# ---------------------------------------------------------------------------
# Fee policy and settings (doc 06 section 7.9)
# ---------------------------------------------------------------------------
@router.get("/settings/fee_policy", response_model=list[FeePolicyOut])
async def list_fee_policies(session: DbSession, user: CurrentUser) -> list[FeePolicyOut]:
    rows = (await session.execute(select(FeePolicy).order_by(FeePolicy.id))).scalars().all()
    return [FeePolicyOut.model_validate(row) for row in rows]


@router.post("/settings/fee_policy", response_model=FeePolicyOut, status_code=201)
async def create_fee_policy(
    body: FeePolicyIn, session: DbSession, user: RequireAdmin, request: Request
) -> FeePolicyOut:
    if body.is_active:
        # Exactly one policy is active; the fee service reads "the" active one.
        for existing in (await session.execute(select(FeePolicy))).scalars().all():
            existing.is_active = False
    policy = FeePolicy(**body.model_dump())
    session.add(policy)
    await session.flush()
    await audit(
        session, user, "fee_policy.create", "fee_policy", policy.id, body.model_dump(), request
    )
    await session.commit()
    return FeePolicyOut.model_validate(policy)


@router.patch("/settings/fee_policy/{policy_id}", response_model=FeePolicyOut)
async def patch_fee_policy(
    policy_id: int,
    body: FeePolicyIn,
    session: DbSession,
    user: RequireAdmin,
    request: Request,
) -> FeePolicyOut:
    policy = await session.get(FeePolicy, policy_id)
    if policy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fee policy not found")
    if body.is_active:
        for existing in (await session.execute(select(FeePolicy))).scalars().all():
            existing.is_active = False
    for key, value in body.model_dump().items():
        setattr(policy, key, value)
    await audit(
        session, user, "fee_policy.patch", "fee_policy", policy_id, body.model_dump(), request
    )
    await session.commit()
    return FeePolicyOut.model_validate(policy)


@router.get("/settings/fee_quote", response_model=FeeQuote)
async def fee_quote(
    session: DbSession,
    user: CurrentUser,
    entry_ts: datetime = Query(description="Stay start, ISO 8601 with timezone"),
    exit_ts: datetime = Query(description="Stay end, ISO 8601 with timezone"),
    vehicle_class: VehicleClass | None = Query(default=None),
) -> FeeQuote:
    """What the active policy would charge. The tariff depends on time of day, so
    a duration alone is no longer enough to answer this."""
    policy = await get_active_policy(session, vehicle_class)
    if policy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No active fee policy")
    try:
        result = compute_fee(entry_ts, exit_ts, policy)
    except ValueError as exc:
        # A naive or mixed-awareness entry_ts/exit_ts: a client error, not a
        # server error - reject it the same way FastAPI itself would reject an
        # unparsable query parameter, rather than letting it surface as a 500.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return FeeQuote(
        duration_s=max(0, int((exit_ts - entry_ts).total_seconds())),
        fee=result.fee,
        currency=result.currency,
        policy_id=policy.id,
        breakdown=result.breakdown,
    )


@router.get("/settings/thresholds", response_model=ThresholdSettings)
async def get_thresholds(user: CurrentUser) -> ThresholdSettings:
    """The values the platform is running with.

    Read-only here: these are process settings loaded from the environment, and
    a change that survives a restart has to be made in .env, not in a form that
    silently diverges from it.
    """
    return ThresholdSettings(
        offline_after_s=app_settings.node_offline_after_s,
        stale_after_s=app_settings.board_stale_after_s,
    )


@router.get("/settings/retention", response_model=RetentionSettings)
async def get_retention(user: CurrentUser) -> RetentionSettings:
    """The retention policies configured on the hypertables (FR-7.9, NFR-9)."""
    return RetentionSettings(media_days=app_settings.media_retention_days)


@router.get("/settings/version", response_model=Message)
async def version(user: CurrentUser) -> Message:
    return Message(detail=f"{app_settings.app_name} {app_settings.version}")
