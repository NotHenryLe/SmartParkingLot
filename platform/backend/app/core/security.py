"""Password hashing and JWT issuing - NFR-8.

Access + refresh pair with roles admin / operator / viewer. Refresh tokens carry
a distinct token type so a refresh token cannot be replayed as an access token.
"""

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from passlib.context import CryptContext
from sp_schemas.enums import UserRole

from ..config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

TOKEN_TYPE_ACCESS = "access"
TOKEN_TYPE_REFRESH = "refresh"

#: Ordered by privilege. A route requiring "operator" also admits "admin".
ROLE_RANK: dict[UserRole, int] = {
    UserRole.VIEWER: 0,
    UserRole.OPERATOR: 1,
    UserRole.ADMIN: 2,
}


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return pwd_context.verify(password, password_hash)
    except Exception:
        return False


def role_allows(actual: UserRole | str, required: UserRole) -> bool:
    try:
        actual_role = UserRole(actual)
    except ValueError:
        return False
    return ROLE_RANK[actual_role] >= ROLE_RANK[required]


def _encode(subject: str, token_type: str, expires: timedelta, extra: dict[str, Any]) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires).timestamp()),
        **extra,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(user_id: int, username: str, role: UserRole | str) -> str:
    return _encode(
        str(user_id),
        TOKEN_TYPE_ACCESS,
        timedelta(minutes=settings.access_token_minutes),
        {"username": username, "role": str(role)},
    )


def create_refresh_token(user_id: int) -> str:
    return _encode(
        str(user_id), TOKEN_TYPE_REFRESH, timedelta(days=settings.refresh_token_days), {}
    )


def decode_token(token: str, expected_type: str) -> dict[str, Any] | None:
    """Return the claims, or None for anything not verifiably valid."""
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    if claims.get("type") != expected_type:
        return None
    return claims
