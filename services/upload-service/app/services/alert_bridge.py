"""
Creates real Alert records in alert-service from a diagnostic
analysis's findings[].

Every call to alert-service's internal pipeline routes carries the shared
X-Internal-Token header (see services/shared/internal_auth.py).
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import httpx

from services.shared.internal_auth import internal_headers

from services.shared.health_scoring import canonical_severity

logger = logging.getLogger(__name__)

_ALERT_SEVERITY = {"critical": "critical", "warning": "warning"}

# ASSUMPTION FLAGGED: upload-service's config.py wasn't available when
# this was written, so this doesn't assume a specific settings field
# exists. Falls back to the standard docker-compose service name/port
# (matches every other service's internal URL pattern seen elsewhere in
# this project) if `settings.alert_service_url` isn't defined.
_DEFAULT_ALERT_SERVICE_URL = "http://alert-service:8005"


async def delete_alerts_for_upload(upload_id: str, settings: Any = None) -> int:
    """Remove all alerts whose evidence is one uploaded output file."""
    alert_service_url = getattr(settings, "alert_service_url", _DEFAULT_ALERT_SERVICE_URL)
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.delete(f"{alert_service_url}/api/v1/alerts/source-upload/{upload_id}", headers=_headers(settings))
            if resp.status_code in (200, 204):
                data = resp.json() if resp.content else {}
                return int(data.get("deleted", 0))
            logger.warning("alert cleanup rejected for upload=%s: %s %s", upload_id, resp.status_code, resp.text)
    except Exception as exc:
        logger.warning("Failed to clean alerts for upload=%s: %s", upload_id, exc)
    return 0


async def delete_alerts_for_asset(asset_id: str, settings: Any = None, *, strict: bool = False) -> int:
    """Remove all alerts attached to an asset that is being deleted.

    strict=True is used by the permanent asset-delete cascade so the core
    asset row is not removed while alert-service is unavailable.
    """
    alert_service_url = getattr(settings, "alert_service_url", _DEFAULT_ALERT_SERVICE_URL)
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.delete(f"{alert_service_url}/api/v1/alerts/source-asset/{asset_id}", headers=_headers(settings))
            if resp.status_code in (200, 204):
                data = resp.json() if resp.content else {}
                return int(data.get("deleted", 0))
            message = f"alert cleanup rejected for asset={asset_id}: {resp.status_code} {resp.text}"
            logger.warning(message)
            if strict:
                raise RuntimeError(message)
    except Exception as exc:
        logger.warning("Failed to clean alerts for asset=%s: %s", asset_id, exc)
        if strict:
            raise
    return 0


def _finding_payload(finding: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    canonical = canonical_severity(finding.get("severity"))
    severity = _ALERT_SEVERITY.get(canonical)
    # Low alerts are opt-in. They are only sent when the rulebook run asked
    # for them, so ordinary informational findings stay quiet.
    if severity is None and finding.get("rulebook_alert") and canonical == "informational":
        severity = "informational"
    if severity is None:
        return None
    metric = finding.get("metric")
    resource = finding.get("resource")
    description = finding.get("message", "")
    if resource:
        description = f"[{resource}] {description}"
    title = (
        (str(metric).replace("_", " ").title() + " Threshold") if metric
        else str(finding.get("type", "finding")).replace("_", " ").title()
    )
    return {
        "severity": severity,
        "title": title,
        "description": description,
        "category_key": finding.get("category"),
        "metric_key": metric,
        "resource_key": str(resource) if resource else None,
        "metric_value": finding.get("value") if isinstance(finding.get("value"), (int, float)) else None,
        "metric_unit": finding.get("unit") or None,
        "metric_score": finding.get("metric_score") if isinstance(finding.get("metric_score"), (int, float)) else None,
        "threshold_warning": finding.get("threshold_warning") if isinstance(finding.get("threshold_warning"), (int, float)) else None,
        "threshold_critical": finding.get("threshold_critical") if isinstance(finding.get("threshold_critical"), (int, float)) else None,
        "threshold_direction": finding.get("threshold_direction") or None,
    }


async def synchronise_asset_alerts(
        findings: List[Dict[str, Any]],
        asset_id: str,
        client_id: Optional[str],
        *,
        upload_id: str,
        analysis_id: Optional[str],
        source_filename: Optional[str],
        is_latest: bool,
        other_upload_ids: List[str],
        settings: Any = None,
) -> int:
    """The latest generated file owns the open alerts.

    Alerts from an older generated file are marked superseded. They are deleted
    only when that uploaded file is deleted. ``other_upload_ids`` is retained
    so callers can keep passing the sibling files; latest-ness is decided by
    the caller from the file's generated timestamp.
    """
    del other_upload_ids
    if is_latest and not client_id:
        logger.warning("Alert sync for asset_id=%s has no client_id; existing breaches will be superseded but new ones cannot be opened", asset_id)
    alert_service_url = getattr(settings, "alert_service_url", _DEFAULT_ALERT_SERVICE_URL)
    payload = {
        "asset_id": asset_id,
        "client_id": client_id,
        "upload_id": upload_id,
        "analysis_id": analysis_id,
        "source_filename": source_filename,
        "is_latest": is_latest,
        "findings": [item for item in (_finding_payload(finding) for finding in findings) if item],
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(f"{alert_service_url}/api/v1/alerts/apply-latest", json=payload, headers=_headers(settings))
            if resp.status_code in (200, 201):
                return int((resp.json() or {}).get("created", 0))
            logger.warning("alert sync rejected for asset_id=%s: %s %s", asset_id, resp.status_code, resp.text)
    except Exception as exc:
        logger.warning("Failed to sync alerts for asset_id=%s: %s", asset_id, exc)
    return 0


def _headers(settings: Any) -> dict:
    if settings is None:
        from app.config import settings as _s
        settings = _s
    return internal_headers(settings)


async def promote_latest_alerts(asset_id: str, keep_upload_id: Optional[str], settings: Any = None) -> None:
    """After a file is deleted, the next latest generated file owns open alerts."""
    alert_service_url = getattr(settings, "alert_service_url", _DEFAULT_ALERT_SERVICE_URL)
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{alert_service_url}/api/v1/alerts/promote-latest",
                json={"asset_id": asset_id, "keep_upload_id": keep_upload_id},
                headers=_headers(settings),
            )
            if resp.status_code not in (200, 201):
                logger.warning("alert promote rejected for asset_id=%s: %s %s", asset_id, resp.status_code, resp.text)
    except Exception as exc:
        logger.warning("Failed to promote alerts for asset_id=%s: %s", asset_id, exc)
