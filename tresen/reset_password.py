"""For an owner who is locked out. Run it on the server:

    docker compose exec app python -m tresen.reset_password mara@example.com
"""

import os
import secrets
import sys

import sqlalchemy as sa

from . import auth
from . import db as d
from .db import Database


def reset(db: Database, email: str) -> str | None:
    with db.shared() as c:
        user_id = c.scalar(sa.select(d.users.c.id).where(d.users.c.email == email.strip().lower()))
    if user_id is None:
        return None
    password = secrets.token_urlsafe(12)
    auth.set_password(db, user_id, password)
    return password


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    password = reset(Database(os.environ.get("TRESEN_DB", "sqlite:///tresen.db")), sys.argv[1])
    sys.exit("There is no account with this email address.") if password is None else print(f"New password: {password}")
