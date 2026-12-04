"""Owner-side migration for auth-service: Alembic, app role and RLS."""

import os
import subprocess
import sys
from pathlib import Path

from services.shared.migrate import owner_url, run
from services.shared.rls import TablePolicy, column_policy

POLICIES = [
    # Platform administrators have no client; only the bypass policies see them.
    column_policy("users", "client_id"),
    # Roles without a client are platform-defined and visible to every tenant.
    # Consent records belong to the user's client (platform admins: none).
    column_policy("user_consents", "client_id"),
    column_policy("custom_roles", "client_id", shared_when_null=True),
    # API keys belong to their owner's client (platform admins: none).
    column_policy("api_keys", "client_id"),
    column_policy("member_invites", "client_id"),
    # Tenants see their own audit trail. Inserts may also carry no tenant
    # (for example a failed login for an unknown email).
    TablePolicy(
        "audit_logs",
        "tenant_id = public.baseline_current_client()",
        "tenant_id IS NULL OR tenant_id = public.baseline_current_client()",
    ),
]


async def schema(engine):
    env = dict(os.environ, AUTH_DATABASE_URL=owner_url())
    subprocess.run(["alembic", "upgrade", "head"], cwd=Path(__file__).resolve().parents[1],
                   env=env, check=True)


if __name__ == "__main__":
    sys.exit(run([(owner_url(), schema, POLICIES)]))
