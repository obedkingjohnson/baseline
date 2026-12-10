"""
Syncs an asset's status/health_score/last_check from its most recently
GENERATED output file analysis (by the file's own embedded date, not
upload time or analysis-run time).

Uses raw SQL rather than an ORM model for the `assets` table, because
`assets.status` is a native Postgres enum type (assetstatus) owned by
core-service. Mapping it as a plain string in an ORM class causes a
type-mismatch error on UPDATE; casting explicitly in SQL avoids that.

IMPORTANT: the Postgres enum's labels are the Python AssetStatus enum's
MEMBER NAMES (uppercase: ONLINE, WARNING, CRITICAL, MAINTENANCE, UNKNOWN),
not the lowercase `.value` strings used elsewhere in the app  -  this is
SQLAlchemy's default behavior for Enum() columns unless values_callable
is set. Sending a lowercase value raises
"invalid input value for enum assetstatus".
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.output_file import OutputFileAnalysis
from services.shared.health_scoring import asset_score

logger = logging.getLogger(__name__)

# Maps analysis health status -> core-service AssetStatus enum LABELS (uppercase)
_STATUS_MAP = {
    # Canonical analysis severities
    "healthy": "ONLINE",
    "pass": "ONLINE",
    "low": "ONLINE",
    "warning": "WARNING",
    "moderate": "WARNING",
    "critical": "CRITICAL",
    # Legacy values kept only for old rows during transition
    "passed": "ONLINE",
    "failed": "CRITICAL",
    "info": "ONLINE",
    "information": "ONLINE",
    "unknown": "UNKNOWN",
    "not_assessed": "UNKNOWN",
}


def _generated_at(analysis: OutputFileAnalysis) -> datetime | None:
    """The output file's own generated date, from parsed_metrics.date  -  NOT created_at/completed_at.

    Always returns a timezone-AWARE datetime (UTC) if parseable, never a
    naive one. Older analyses (from the pre-JSON-pipeline text parser)
    stored naive date strings like "2025-04-22T16:01:03"; the current
    pipeline stores timezone-aware ones like "2026-08-23T09:51:00+00:00".
    Comparing a naive and an aware datetime with `>` raises a TypeError
    in Python  -  this silently broke every sync comparison involving an
    old-style analysis, since the caller wraps everything in a broad
    try/except that swallows exactly this kind of error. Normalizing
    here (assuming UTC for any naive value, which matches how every
    date in this system is actually recorded) fixes that at the source.
    """
    date_str = (analysis.parsed_metrics or {}).get("date")
    if not date_str:
        return None
    try:
        parsed = datetime.fromisoformat(date_str)
    except (ValueError, TypeError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _inputs(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            loaded = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return loaded if isinstance(loaded, dict) else {}
    return {}


async def _asset_headline(db: AsyncSession, asset_id, analysis: OutputFileAnalysis) -> tuple[float | None, str]:
    """Exclusion-adjusted asset score. The analysis row is not modified."""
    row = (await db.execute(
        sa.text("SELECT assessment_inputs FROM assets WHERE id = :id"),
        {"id": asset_id},
    )).mappings().first()
    inputs = _inputs(row["assessment_inputs"]) if row else {}
    parsed = dict(analysis.parsed_metrics or {})
    parsed["health_checks"] = analysis.health_checks if isinstance(analysis.health_checks, list) else []
    score, status = asset_score(
        parsed,
        inputs.get("excluded_categories"),
        inputs.get("excluded_checks"),
        analysis.overall_health_score,
        analysis.overall_status,
    )
    if score is None:
        return None, status or "not_assessed"
    return float(score), status


async def _write_asset_score(db: AsyncSession, *, asset_id, status: str, health_score: float | None, last_check: datetime) -> None:
    """Persist the headline score. A status-enum mismatch must not drop the number."""
    params = {
        "status": status,
        "health_score": health_score,
        "last_check": last_check,
        "asset_id": str(asset_id),
    }
    try:
        async with db.begin_nested():
            await db.execute(
                sa.text(
                    """
                    UPDATE assets
                    SET status = CAST(:status AS assetstatus),
                        health_score = :health_score,
                        last_check = :last_check
                    WHERE id = CAST(:asset_id AS uuid)
                    """
                ),
                params,
            )
    except Exception as exc:
        logger.warning("Asset status cast failed for %s (%s); writing the score anyway", asset_id, exc)
        await db.execute(
            sa.text(
                """
                UPDATE assets
                SET health_score = :health_score,
                    last_check = :last_check
                WHERE id = CAST(:asset_id AS uuid)
                """
            ),
            params,
        )
    await db.commit()


def analysis_ip_address(analysis: OutputFileAnalysis) -> str | None:
    """IP address list stored on the analysis, or read from its stored capture.

    Analyses made before IP extraction have no ``ip_address`` in
    parsed_metrics, so the stored raw capture is read the same way a new
    upload is.
    """
    parsed = analysis.parsed_metrics if isinstance(analysis.parsed_metrics, dict) else {}
    stored = parsed.get("ip_address")
    if isinstance(stored, str) and stored.strip():
        return stored.strip()[:255]
    sections = analysis.raw_sections if isinstance(analysis.raw_sections, dict) else {}
    collection = sections.get("collection")
    if not isinstance(collection, str) or not collection.strip():
        return None
    from services.shared.assessment.ip_address import format_ip_addresses, ip_addresses_from

    found = format_ip_addresses(ip_addresses_from(collection))
    return found[:255] if found else None


async def _write_asset_ip(db: AsyncSession, asset_id, ip_address: str | None) -> None:
    """Store the IP from the latest upload. A capture with no IP keeps the last known one."""
    if not ip_address:
        return
    try:
        async with db.begin_nested():
            await db.execute(
                sa.text("UPDATE assets SET ip_address = :ip WHERE id = CAST(:asset_id AS uuid)"),
                {"ip": ip_address, "asset_id": str(asset_id)},
            )
        await db.commit()
    except Exception as exc:
        logger.warning("Asset IP update failed for %s: %s", asset_id, exc)


async def sync_asset_from_analysis(db: AsyncSession, analysis: OutputFileAnalysis) -> None:
    """
    After an analysis completes, check whether its output file is the most
    recently GENERATED one for this asset. If so (or if it's the only one),
    update the asset's status, health_score, and last_check.

    This function deliberately swallows all exceptions internally  -  a
    failure here must never turn an already-successful analysis into an
    error response for the caller. Errors are logged instead.
    """
    try:
        if not analysis.asset_id:
            return

        this_generated_at = _generated_at(analysis)

        # Fetch all other completed analyses for this asset
        stmt = sa.select(OutputFileAnalysis).where(
            OutputFileAnalysis.asset_id == analysis.asset_id,
            OutputFileAnalysis.status == "completed",
            OutputFileAnalysis.id != analysis.id,
            )
        result = await db.execute(stmt)
        others = result.scalars().all()

        if others:
            for other in others:
                other_generated_at = _generated_at(other)
                if this_generated_at is None and other_generated_at is not None:
                    return  # another file has a known date  -  can't beat "unknown"
                if this_generated_at is not None and other_generated_at is not None:
                    if other_generated_at > this_generated_at:
                        return  # a more recently-generated file already exists

        # This is the most recent (or only) output file for this asset  -  update the asset row.
        # Raw SQL with explicit CAST avoids the assetstatus enum type mismatch.
        # Exclusions change this asset headline only. The analysis row stays
        # the file's own score.
        score, status = await _asset_headline(db, analysis.asset_id, analysis)
        mapped_status = _STATUS_MAP.get(status, "UNKNOWN")
        last_check = analysis.completed_at or datetime.now(timezone.utc)

        await _write_asset_score(
            db,
            asset_id=analysis.asset_id,
            status=mapped_status,
            health_score=score,
            last_check=last_check,
        )
        await _write_asset_ip(db, analysis.asset_id, analysis_ip_address(analysis))

    except Exception as exc:
        # Never let a sync failure affect the caller's already-successful analysis result.
        logger.warning("sync_asset_from_analysis failed for asset_id=%s: %s", analysis.asset_id, exc)
        await db.rollback()


async def resync_asset_after_deletion(db: AsyncSession, asset_id) -> None:
    """
    Call this after an upload (and its cascade-deleted analysis) is removed.
    Re-checks what analyses remain for the asset and updates the asset row
    to reflect the new most-recently-generated one  -  or resets to defaults
    if no analyses remain at all.

    Without this, deleting an upload leaves the asset's status/health_score/
    last_check pointing at data that no longer exists in output_file_analyses.
    """
    try:
        if not asset_id:
            return

        stmt = sa.select(OutputFileAnalysis).where(
            OutputFileAnalysis.asset_id == asset_id,
            OutputFileAnalysis.status == "completed",
            )
        result = await db.execute(stmt)
        remaining = result.scalars().all()

        if not remaining:
            # No analyses left at all  -  reset the asset back to defaults
            await db.execute(
                sa.text(
                    """
                    UPDATE assets
                    SET status = CAST('UNKNOWN' AS assetstatus),
                        health_score = NULL,
                        last_check = NULL
                    WHERE id = :asset_id
                    """
                ),
                {"asset_id": asset_id},
            )
            await db.commit()
            await _promote_alerts(asset_id, None)
            return

        # Some analyses remain  -  find whichever is most recently GENERATED
        latest = max(remaining, key=lambda a: _generated_at(a) or datetime.min.replace(tzinfo=timezone.utc))
        score, status = await _asset_headline(db, asset_id, latest)
        mapped_status = _STATUS_MAP.get(status, "UNKNOWN")

        await _write_asset_score(
            db,
            asset_id=asset_id,
            status=mapped_status,
            health_score=score,
            last_check=latest.completed_at or datetime.now(timezone.utc),
        )
        await _write_asset_ip(db, asset_id, analysis_ip_address(latest))
        await _promote_alerts(asset_id, str(latest.upload_id))

    except Exception as exc:
        logger.warning("resync_asset_after_deletion failed for asset_id=%s: %s", asset_id, exc)
        await db.rollback()


async def _promote_alerts(asset_id, keep_upload_id: str | None) -> None:
    try:
        from app.config import settings as app_settings
        from app.services.alert_bridge import promote_latest_alerts
        await promote_latest_alerts(str(asset_id), keep_upload_id, settings=app_settings)
    except Exception as exc:
        logger.warning("alert promotion failed for asset_id=%s: %s", asset_id, exc)