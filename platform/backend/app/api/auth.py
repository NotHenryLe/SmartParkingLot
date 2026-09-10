"""Authentication - JWT access + refresh."""

from fastapi import APIRouter, HTTPException, Request, status
from sp_schemas.api import LoginRequest, Message, RefreshRequest, TokenPair, UserOut
from sqlalchemy import select

from ..config import settings
from ..core.security import (
    TOKEN_TYPE_REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_password,
)
from ..models import User
from .deps import CurrentUser, DbSession, audit

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login", response_model=TokenPair)
async def login(body: LoginRequest, session: DbSession, request: Request) -> TokenPair:
    user = (
        await session.execute(select(User).where(User.username == body.username))
    ).scalars().first()

    # One message for both branches: distinguishing "no such user" from "wrong
    # password" hands an attacker a user enumeration oracle for free.
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account disabled")

    await audit(session, user, "auth.login", "user", user.id, request=request)
    await session.commit()
    return TokenPair(
        access_token=create_access_token(user.id, user.username, user.role),
        refresh_token=create_refresh_token(user.id),
        expires_in=settings.access_token_minutes * 60,
    )


@router.post("/refresh", response_model=TokenPair)
async def refresh(body: RefreshRequest, session: DbSession) -> TokenPair:
    claims = decode_token(body.refresh_token, TOKEN_TYPE_REFRESH)
    if claims is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")

    user = await session.get(User, int(claims["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive or unknown")

    return TokenPair(
        access_token=create_access_token(user.id, user.username, user.role),
        refresh_token=create_refresh_token(user.id),
        expires_in=settings.access_token_minutes * 60,
    )


@router.post("/logout", response_model=Message)
async def logout(user: CurrentUser, session: DbSession, request: Request) -> Message:
    """Audits the event and lets the client discard its tokens.

    Tokens are stateless, so this cannot revoke an already-issued access token -
    it expires on its own within access_token_minutes. Saying so plainly is
    better than implying a revocation the design does not provide.
    """
    await audit(session, user, "auth.logout", "user", user.id, request=request)
    await session.commit()
    return Message(detail="Logged out")


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user
