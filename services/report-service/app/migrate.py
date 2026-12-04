"""Owner-side migration for report-service: tables, app role and RLS."""

import sys

from services.shared.migrate import owner_url, run
from services.shared.rls import column_policy
from services.shared.schema import ensure_tables
from app.models.report import Report, ReportLayout, ReportSchedule, ReportTemplate

POLICIES = [
    column_policy("reports", "client_id"),
    column_policy("report_schedules", "client_id"),
    column_policy("report_layouts", "client_id"),
]


def extra_tables():
    return []


ADDED_COLUMNS = (
    "ALTER TABLE reports ADD COLUMN IF NOT EXISTS schedule_id uuid",
    "ALTER TABLE reports ADD COLUMN IF NOT EXISTS delivery_status varchar(32)",
    "ALTER TABLE reports ADD COLUMN IF NOT EXISTS delivery_error text",
    "ALTER TABLE reports ADD COLUMN IF NOT EXISTS delivered_at timestamptz",
    "CREATE INDEX IF NOT EXISTS ix_reports_schedule_id ON reports (schedule_id)",
)


async def schema(engine):
    from sqlalchemy import text

    await ensure_tables(engine, [ReportTemplate.__table__, Report.__table__,
                                 ReportSchedule.__table__, ReportLayout.__table__, *extra_tables()])
    async with engine.begin() as conn:
        for stmt in ADDED_COLUMNS:
            await conn.execute(text(stmt))


if __name__ == "__main__":
    sys.exit(run([(owner_url(), schema, POLICIES)]))
