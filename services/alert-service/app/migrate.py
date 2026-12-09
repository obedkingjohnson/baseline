"""Owner-side migration for alert-service: tables, Alembic, app role and RLS.

The alert Alembic history only alters tables that early deployments created
outside Alembic. On a fresh database the tables are created from the models
(already at the latest shape) and Alembic is stamped at head; otherwise
``alembic upgrade head`` runs.
"""

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import text

from services.shared.migrate import owner_url, run
from services.shared.rls import column_policy, parent_policy
from services.shared.schema import ensure_tables
from app.models.alert import Alert, AlertPolicy, AlertTimeline
from app.models.metric import MetricAlertRule, MetricAlertState, MetricSilence

SERVICE_DIR = Path(__file__).resolve().parents[1]

POLICIES = [
    column_policy("alerts", "client_id"),
    column_policy("alert_policies", "client_id"),
    parent_policy("alert_timeline", "alert_id", "alerts"),
    column_policy("maintenance_windows", "client_id"),
    column_policy("oncall_schedules", "client_id"),
    column_policy("metric_alert_rules", "client_id"),
    column_policy("metric_alert_states", "client_id"),
    column_policy("metric_silences", "client_id"),
]


def _alembic(*args: str) -> None:
    env = dict(os.environ, DATABASE_URL=owner_url())
    subprocess.run(["alembic", *args], cwd=SERVICE_DIR, env=env, check=True)


async def schema(engine):
    async with engine.connect() as conn:
        exists = (await conn.execute(text("SELECT to_regclass('public.alerts')"))).scalar()
    if exists:
        _alembic("upgrade", "head")
        await ensure_tables(engine, extra_tables())
        return
    await ensure_tables(engine, [Alert.__table__, AlertPolicy.__table__, AlertTimeline.__table__,
                                 *extra_tables()])
    _alembic("stamp", "head")


def extra_tables():
    """Tables added after the Alembic baseline (created if missing)."""
    from app.models.ops import MaintenanceWindow, OnCallSchedule

    return [MaintenanceWindow.__table__, OnCallSchedule.__table__,
            MetricAlertRule.__table__, MetricAlertState.__table__, MetricSilence.__table__]


if __name__ == "__main__":
    sys.exit(run([(owner_url(), schema, POLICIES)]))
