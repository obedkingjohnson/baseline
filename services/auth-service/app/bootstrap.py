"""Create the first platform administrator (idempotent).

Runs from entrypoint.sh after migrations. When no active PLATFORM_ADMIN
exists and BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD are set, it
creates one with an argon2 hash and must_change_password=True, so the
first login goes through the forced onboarding (new password, then TOTP).
Nothing is created when an administrator already exists, so the variables
can be removed after the first start.

Usage (manual): python -m app.bootstrap
"""

import asyncio
import logging
import os
import sys

from sqlalchemy import select

from services.shared import rls
from app.database import async_session_factory, engine
from app.models.user import RoleEnum, User
from services.shared.security import hash_password

logger = logging.getLogger("auth.bootstrap")
MIN_LENGTH = 12


async def ensure_admin(email: str | None, password: str | None, full_name: str = "Platform Administrator") -> str:
    with rls.system_context():
        return await _ensure_admin(email, password, full_name)


async def _ensure_admin(email: str | None, password: str | None, full_name: str) -> str:
    async with async_session_factory() as session:
        existing = await session.execute(
            select(User.id).where(User.role == RoleEnum.PLATFORM_ADMIN, User.is_active.is_(True)).limit(1)
        )
        if existing.first() is not None:
            return "exists"
        if not email or not password:
            return "skipped"
        if len(password) < MIN_LENGTH:
            raise ValueError(f"BOOTSTRAP_ADMIN_PASSWORD must be at least {MIN_LENGTH} characters")
        user = User(
            email=email.strip().lower(),
            hashed_password=hash_password(password),
            full_name=full_name,
            role=RoleEnum.PLATFORM_ADMIN,
            client_id=None,
            is_active=True,
            mfa_enabled=False,
            must_change_password=True,
        )
        session.add(user)
        await session.commit()
        return "created"


async def _main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        result = await ensure_admin(
            os.getenv("BOOTSTRAP_ADMIN_EMAIL"),
            os.getenv("BOOTSTRAP_ADMIN_PASSWORD"),
            os.getenv("BOOTSTRAP_ADMIN_NAME", "Platform Administrator"),
        )
    finally:
        await engine.dispose()
    messages = {
        "exists": "A platform administrator already exists; nothing to do.",
        "skipped": "No platform administrator exists and BOOTSTRAP_ADMIN_EMAIL/PASSWORD are not set.",
        "created": "Created the first platform administrator (password change and MFA enrolment required at first login).",
    }
    logger.info(messages[result])
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(_main()))
