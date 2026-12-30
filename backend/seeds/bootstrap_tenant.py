"""Create a new bakery tenant with its first OWNER account."""
from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import re

from sqlalchemy import select

import app.core.models_registry  # noqa: F401
from app.core.database import close_db, get_session_factory
from app.core.security import hash_password
from app.domains.auth.models import Role, TenantMembership, User
from app.domains.tenants.models import Tenant, TenantSettings


async def bootstrap(slug: str, name: str, email: str, full_name: str, password: str) -> None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,63}", slug):
        raise SystemExit("Invalid slug")
    if len(password) < 12:
        raise SystemExit("Password must be at least 12 characters")
    email = email.strip().lower()
    try:
        async with get_session_factory()() as db:
            if (await db.execute(select(Tenant.id).where(Tenant.slug == slug))).first():
                raise SystemExit("Tenant already exists")
            if (await db.execute(select(User.id).where(User.email == email))).first():
                raise SystemExit("User already exists")
            tenant = Tenant(slug=slug, name=name, default_currency="KZT")
            user = User(email=email, full_name=full_name, password_hash=hash_password(password), is_active=True)
            db.add_all([tenant, user])
            await db.flush()
            db.add(TenantSettings(tenant_id=tenant.id))
            db.add(TenantMembership(tenant_id=tenant.id, user_id=user.id, role=Role.OWNER.value))
            await db.commit()
            print(f"Created tenant {slug} with owner {email}")
    finally:
        await close_db()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--email", required=True)
    ap.add_argument("--full-name", default="Owner")
    a = ap.parse_args()
    pwd = os.environ.get("BOOTSTRAP_PASSWORD") or getpass.getpass("Owner password: ")
    asyncio.run(bootstrap(a.slug, a.name, a.email, a.full_name, pwd))
