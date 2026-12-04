"""Row-level security (RLS) plumbing shared by every service.

Services connect to PostgreSQL as the non-owner role ``baseline_app``. Every
tenant table has RLS enabled and FORCED, with policies that read three
transaction-local settings:

* ``app.current_client_id``  the caller's client (tenant) UUID
* ``app.is_platform_admin``  ``on`` for platform administrators
* ``app.rls_context``        ``system`` for trusted service code paths
                             (login lookup, internal routes, workers)

``install()`` registers a SQLAlchemy ``after_begin`` hook so each new
transaction gets these settings from a context variable. The request's
auth dependency fills the variable from the verified JWT; trusted code
paths wrap their work in ``system_context()``. With nothing set, the
policies match no rows, so a forgotten context fails closed.

``apply_rls()`` and ``ensure_app_role()`` are the migration side: they run
as the table owner from each service's ``app.migrate`` job.
"""

from __future__ import annotations

import contextlib
import re
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterable, Iterator, Optional

from sqlalchemy import event, text
from sqlalchemy.orm import Session

APP_ROLE = "baseline_app"


@dataclass(frozen=True)
class RlsContext:
    client_id: Optional[str] = None
    platform_admin: bool = False
    system: bool = False


_ctx: ContextVar[Optional[RlsContext]] = ContextVar("baseline_rls_context", default=None)
_installed = False

_SET_SQL = text(
    "SELECT set_config('app.current_client_id', :client, true),"
    " set_config('app.is_platform_admin', :admin, true),"
    " set_config('app.rls_context', :system, true)"
)


def set_request_context(client_id: Optional[str], role: Optional[str]) -> None:
    """Called by auth dependencies once the JWT is verified."""
    _ctx.set(
        RlsContext(
            client_id=str(client_id) if client_id else None,
            platform_admin=(str(role or "").upper() == "PLATFORM_ADMIN"),
        )
    )


def set_system_request() -> None:
    """Mark the current request as trusted service-to-service traffic."""
    _ctx.set(RlsContext(system=True))


def current() -> Optional[RlsContext]:
    return _ctx.get()


@contextlib.contextmanager
def system_context() -> Iterator[None]:
    """Run trusted service code (workers, internal routes, login lookups)."""
    token = _ctx.set(RlsContext(system=True))
    try:
        yield
    finally:
        _ctx.reset(token)


@contextlib.contextmanager
def tenant_context(client_id: Optional[str]) -> Iterator[None]:
    """Act as one tenant (used by workers that process one client's data)."""
    token = _ctx.set(RlsContext(client_id=str(client_id) if client_id else None))
    try:
        yield
    finally:
        _ctx.reset(token)


def _apply(session, transaction, connection) -> None:
    ctx = _ctx.get() or RlsContext()
    connection.execute(
        _SET_SQL,
        {
            "client": ctx.client_id or "",
            "admin": "on" if ctx.platform_admin else "off",
            "system": "system" if ctx.system else "",
        },
    )


def install() -> None:
    """Register the per-transaction hook once per process."""
    global _installed
    if not _installed:
        event.listen(Session, "after_begin", _apply)
        _installed = True


# ---------------------------------------------------------------------------
# Migration side (runs as the table owner)
# ---------------------------------------------------------------------------

_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")

FUNCTIONS_SQL = """
CREATE OR REPLACE FUNCTION public.baseline_current_client() RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT NULLIF(current_setting('app.current_client_id', true), '')::uuid
$$;
CREATE OR REPLACE FUNCTION public.baseline_is_platform_admin() RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce(current_setting('app.is_platform_admin', true), '') = 'on'
$$;
CREATE OR REPLACE FUNCTION public.baseline_is_system() RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce(current_setting('app.rls_context', true), '') = 'system'
$$;
"""


@dataclass(frozen=True)
class TablePolicy:
    """How one table maps to a tenant.

    ``using`` is the tenant predicate. ``check`` (defaults to ``using``) is
    applied to inserted and updated rows.
    """

    table: str
    using: str
    check: Optional[str] = None
    # Skip silently when the table does not exist (tables created by
    # optional init scripts, e.g. the legacy ``metrics`` hypertable).
    optional: bool = False


def column_policy(table: str, column: str, *, text_column: bool = False,
                  shared_when_null: bool = False) -> TablePolicy:
    col = f"{column}::text = public.baseline_current_client()::text" if text_column \
        else f"{column} = public.baseline_current_client()"
    using = f"({column} IS NULL OR {col})" if shared_when_null else col
    return TablePolicy(table, using, col)


def lookup_policy(table: str, column: str, lookup: str, key: str = "asset_id",
                  tenant_column: str = "client_id", optional: bool = False) -> TablePolicy:
    """Tenant comes from a mapping table in the same database (used where the
    real parent lives in another database, e.g. metrics -> assets)."""
    pred = (f"EXISTS (SELECT 1 FROM public.{lookup} m WHERE m.{key} = {table}.{column}"
            f" AND m.{tenant_column} = public.baseline_current_client())")
    return TablePolicy(table, pred, pred, optional)


def parent_policy(table: str, fk: str, parent: str) -> TablePolicy:
    """Child rows are visible when the parent row is (parent RLS applies)."""
    pred = f"EXISTS (SELECT 1 FROM public.{parent} p WHERE p.id = {table}.{fk})"
    return TablePolicy(table, pred, pred)


async def ensure_app_role(conn, password: str, database: str) -> None:
    """Create or update the non-owner login role and its grants."""
    if not password:
        raise RuntimeError("APP_DB_PASSWORD is required to create the application role")
    exists = (await conn.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE})).scalar()
    # Role DDL cannot take bind parameters; the password is quoted with
    # quote_literal on the server, never interpolated by Python.
    quoted = (await conn.execute(text("SELECT quote_literal(:p)"), {"p": password})).scalar()
    if not exists:
        try:
            await conn.execute(text(
                f"CREATE ROLE {APP_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                f"NOBYPASSRLS PASSWORD {quoted}"))
        except Exception as exc:  # another service's migrate job won the race
            if "already exists" not in str(exc):
                raise
    else:
        await conn.execute(text(f"ALTER ROLE {APP_ROLE} LOGIN NOBYPASSRLS PASSWORD {quoted}"))
    if not _IDENT.match(database):
        raise ValueError("unexpected database name")
    for stmt in (
        f"GRANT CONNECT ON DATABASE {database} TO {APP_ROLE}",
        f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}",
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}",
        f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}",
        f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO {APP_ROLE}",
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}",
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}",
    ):
        await conn.execute(text(stmt))


async def apply_rls(conn, policies: Iterable[TablePolicy]) -> None:
    """Enable and FORCE RLS with tenant, platform-admin and system policies."""
    for statement in FUNCTIONS_SQL.strip().split(";\n"):
        if statement.strip():
            await conn.execute(text(statement))
    for p in policies:
        if not _IDENT.match(p.table):
            raise ValueError(f"bad table name {p.table!r}")
        t = f"public.{p.table}"
        if p.optional and (await conn.execute(
                text("SELECT to_regclass(:t)"), {"t": t})).scalar() is None:
            continue
        await conn.execute(text(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"))
        await conn.execute(text(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY"))
        for name in ("tenant_isolation", "platform_admin_bypass", "system_context"):
            await conn.execute(text(f"DROP POLICY IF EXISTS {name} ON {t}"))
        await conn.execute(text(
            f"CREATE POLICY tenant_isolation ON {t} USING ({p.using}) WITH CHECK ({p.check or p.using})"))
        await conn.execute(text(
            f"CREATE POLICY platform_admin_bypass ON {t} "
            f"USING (public.baseline_is_platform_admin()) WITH CHECK (public.baseline_is_platform_admin())"))
        await conn.execute(text(
            f"CREATE POLICY system_context ON {t} "
            f"USING (public.baseline_is_system()) WITH CHECK (public.baseline_is_system())"))


# Importing this module is enough to protect every Session in the process:
# a service that forgets to call install() would otherwise run with no
# context at all (and fail closed, which is safe but confusing).
install()
