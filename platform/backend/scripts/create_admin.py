"""Create the first admin account, once, from the environment.

NFR-8 forbids default passwords. If ADMIN_PASSWORD is unset this script says so
and exits successfully - the platform boots without an admin rather than booting
with a guessable one, and an operator creates the account with create_user.py.
"""

import sys

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import hash_password
from app.models import User


def main() -> int:
    if not settings.admin_password:
        print(
            '{"level":"WARNING","logger":"create_admin","msg":'
            '"ADMIN_PASSWORD not set; no admin user created. '
            'Run: docker compose exec backend python -m scripts.create_user"}'
        )
        return 0

    engine = create_engine(settings.sync_database_url)
    with Session(engine) as session:
        existing = session.execute(
            select(User).where(User.username == settings.admin_username)
        ).scalars().first()
        if existing is not None:
            print(
                '{"level":"INFO","logger":"create_admin","msg":"admin already exists"}'
            )
            return 0

        session.add(
            User(
                username=settings.admin_username,
                password_hash=hash_password(settings.admin_password),
                role="admin",
                is_active=True,
            )
        )
        session.commit()
        print(
            '{"level":"INFO","logger":"create_admin","msg":"admin created",'
            f'"username":"{settings.admin_username}"}}'
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
