"""Create or update a user from the command line.

    docker compose exec backend python -m scripts.create_user alice operator

The password is read interactively so it never lands in shell history or in
`docker compose logs`.
"""

import getpass
import sys

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import hash_password
from app.models import User

ROLES = ("admin", "operator", "viewer")


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(f"usage: python -m scripts.create_user <username> <{'|'.join(ROLES)}>")
        return 2
    username, role = argv[0], argv[1]
    if role not in ROLES:
        print(f"role must be one of {ROLES}")
        return 2

    password = getpass.getpass("Password: ")
    if len(password) < 8:
        print("Password must be at least 8 characters")
        return 2
    if password != getpass.getpass("Repeat: "):
        print("Passwords do not match")
        return 2

    engine = create_engine(settings.sync_database_url)
    with Session(engine) as session:
        user = session.execute(
            select(User).where(User.username == username)
        ).scalars().first()
        if user is None:
            session.add(
                User(username=username, password_hash=hash_password(password), role=role)
            )
            action = "created"
        else:
            user.password_hash = hash_password(password)
            user.role = role
            user.is_active = True
            action = "updated"
        session.commit()
    print(f"User {username} {action} with role {role}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
