"""Re-score stored analyses with the current category and threshold rules.

Opt-in. Nothing calls this on startup or from a migration. Running it twice
produces the same scores.

From the repository root, with the metadata database URL in the environment
(do not put the password in a file you commit):

    DATABASE_URL=postgresql+asyncpg://... PYTHONPATH=. python scripts/rescore_analyses.py --yes

Add --dry-run to print how many rows would change without writing.
Alerts are not rebuilt here. Open the asset and use Re-evaluate, or upload
the file again, if open alerts should be recreated from the new scores.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from copy import deepcopy

from services.shared.health_scoring import resolve_system_type


def _findings_from_checks(checks) -> list[dict]:
    findings = []
    for check in checks or []:
        if not isinstance(check, dict):
            continue
        details = check.get("details") if isinstance(check.get("details"), dict) else {}
        findings.append({
            "category": details.get("category") or check.get("category"),
            "metric": details.get("metric") or check.get("metric"),
            "severity": check.get("severity") or check.get("status"),
            "message": check.get("message") or "",
            "value": details.get("value"),
            "unit": details.get("unit"),
            "recommendation": check.get("recommendation"),
        })
    return findings


def rescore_payload(parsed_metrics: dict, health_checks, policy: dict) -> dict:
    """Apply the current rules to one stored analysis. Idempotent."""
    from app.services.threshold_evaluator import apply_thresholds

    result = {
        "parsed_metrics": deepcopy(parsed_metrics or {}),
        "findings": _findings_from_checks(health_checks),
        "health_checks": [],
    }
    return apply_thresholds(result, policy)


async def _run(dry_run: bool) -> int:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url or url.startswith("postgresql+asyncpg://baseline_admin:password@"):
        print("Set DATABASE_URL to the metadata database before running this script.", file=sys.stderr)
        print("This script does not read a .env file and will not use a placeholder password.", file=sys.stderr)
        return 2

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession

    from services.shared.rls import system_context
    from services.shared.utils.database import create_engine, get_session_factory
    from app.services.threshold_evaluator import get_effective_thresholds

    engine = create_engine(url)
    factory = get_session_factory(engine)
    changed = 0
    seen = 0
    with system_context():
        async with factory() as session:  # type: AsyncSession
            rows = (await session.execute(text("""
                SELECT a.id AS analysis_id, a.asset_id, a.tenant_id, a.parsed_metrics, a.health_checks,
                       a.overall_health_score, a.overall_status, a.os_type,
                       ast.os_version
                FROM output_file_analyses a
                LEFT JOIN assets ast ON ast.id = a.asset_id
                WHERE a.status = 'completed'
            """))).mappings().all()
            for row in rows:
                seen += 1
                policy = await get_effective_thresholds(
                    session,
                    asset_id=str(row["asset_id"] or ""),
                    tenant_id=str(row["tenant_id"]) if row["tenant_id"] else None,
                    system_type=resolve_system_type(row["os_type"], row["os_version"]),
                    os_version=row["os_version"],
                )
                updated = rescore_payload(row["parsed_metrics"] or {}, row["health_checks"], policy)
                same = (
                    int(row["overall_health_score"] or 0) == updated["overall_health_score"]
                    and (row["overall_status"] or "") == updated["overall_status"]
                    and (row["parsed_metrics"] or {}) == updated["parsed_metrics"]
                )
                if same:
                    continue
                changed += 1
                if dry_run:
                    continue
                await session.execute(text("""
                    UPDATE output_file_analyses
                    SET parsed_metrics = CAST(:parsed AS jsonb),
                        health_checks = CAST(:checks AS jsonb),
                        overall_health_score = :score,
                        overall_status = :status
                    WHERE id = :id
                """), {
                    "parsed": __import__("json").dumps(updated["parsed_metrics"]),
                    "checks": __import__("json").dumps(updated["health_checks"]),
                    "score": updated["overall_health_score"],
                    "status": updated["overall_status"],
                    "id": row["analysis_id"],
                })
            if not dry_run and changed:
                await session.execute(text("""
                    UPDATE assets ast
                    SET health_score = latest.overall_health_score,
                        status = CAST(latest.mapped AS assetstatus)
                    FROM (
                        SELECT DISTINCT ON (asset_id)
                               asset_id,
                               overall_health_score,
                               CASE lower(overall_status)
                                   WHEN 'critical' THEN 'CRITICAL'
                                   WHEN 'warning' THEN 'WARNING'
                                   WHEN 'healthy' THEN 'ONLINE'
                                   ELSE 'UNKNOWN'
                               END AS mapped
                        FROM output_file_analyses
                        WHERE status = 'completed'
                        ORDER BY asset_id, COALESCE(parsed_metrics->>'date', '') DESC, completed_at DESC
                    ) latest
                    WHERE ast.id = latest.asset_id
                """))
                await session.commit()
            elif not dry_run:
                await session.rollback()
    await engine.dispose()
    print(f"{'Would update' if dry_run else 'Updated'} {changed} of {seen} completed analyses.")
    print("Open alerts are unchanged. Re-evaluate an asset in the app if alerts should match the new scores.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Re-score stored analyses. Opt-in and idempotent.")
    parser.add_argument("--yes", action="store_true", help="Apply the update. Without this flag the script only explains itself.")
    parser.add_argument("--dry-run", action="store_true", help="Count rows that would change and do not write.")
    args = parser.parse_args()
    if not args.yes and not args.dry_run:
        print("Refusing to run without --yes or --dry-run.")
        print(__doc__)
        sys.exit(2)
    # Make the upload-service package importable as ``app``.
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    upload = os.path.join(root, "services", "upload-service")
    sys.path[:0] = [upload, root]
    raise SystemExit(asyncio.run(_run(dry_run=bool(args.dry_run))))


if __name__ == "__main__":
    main()
