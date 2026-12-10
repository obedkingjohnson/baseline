"""
Parses the universal diagnostic JSON schema extracted from an uploaded
.tar.gz archive.

This replaces the old raw-text OS-detection parser framework
(services.shared.parsers: auto_detect/BaseParser/get_parser) entirely
for new uploads  -  per product direction, individual OS-specific parsers
no longer have any role in identifying system type; that's already
known directly from the JSON's own `system.os` field. The old framework
is left in place (unused by this path) rather than deleted, in case
anything else still references it.
"""

from __future__ import annotations

import gzip
import io
import json
import os
import re
import tarfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from services.shared.health_catalog import canonical_categories, normalize_category_key
from services.shared.health_scoring import canonical_severity, worst_severity



class TarGzExtractionError(Exception):
    """Raised when the uploaded archive can't be extracted or contains no usable JSON."""


# Two-byte gzip header. Plain captures (aix-snapit, Appendix A, .txt/.log)
# never start with this, so the preview path can skip tar entirely.
_GZIP_MAGIC = b"\x1f\x8b"
_TAR_OPEN_ERROR = "Failed to open archive as tar.gz:"


class FilenameFormatError(Exception):
    """Raised when the uploaded filename doesn't match the expected
    <machine-id>-<YYYYMMDDTHHMMSSZ>.<ext> convention."""


# server-name-20260823T095100Z.tar.gz  -  only the trailing timestamp
# segment and machine-id prefix matter here; the extension can be any
# length (.zip, .tar.gz, .tgz, etc.) since it's not captured, just
# consumed to the end of the string.
# Extension is optional: a manual Appendix A capture often has no suffix.
_FILENAME_PATTERN = re.compile(
    r"^(?P<machine_id>.+)-(?P<timestamp>\d{8}T\d{6}Z)(?:\..+)?$"
)


def filename_hint(filename: str) -> Tuple[str, datetime | None]:
    """Machine id and collection time when the name carries them.

    Arbitrary customer names, extensionless captures and names with spaces
    return an empty machine id and no timestamp. Callers then use the
    capture text and the upload time.
    """
    name = (filename or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1].strip()
    try:
        return parse_filename(name)
    except FilenameFormatError:
        return "", None


def parse_filename(filename: str) -> Tuple[str, datetime]:
    """Extract (machine_id, collected_at) from the upload filename."""
    match = _FILENAME_PATTERN.match(filename)
    if not match:
        raise FilenameFormatError(
            f"Filename '{filename}' does not match the expected "
            f"<machine-id>-<YYYYMMDDTHHMMSSZ>.<ext> convention."
        )
    machine_id = match.group("machine_id")
    timestamp_str = match.group("timestamp")
    collected_at = datetime.strptime(timestamp_str, "%Y%m%dT%H%M%SZ").replace(
        tzinfo=timezone.utc
    )
    return machine_id, collected_at


def load_diagnostic_payload(raw_bytes: bytes) -> Dict[str, Any]:
    """Collector JSON from a tar.gz, or the same JSON uploaded as plain text.

    A name that does not match the machine-id timestamp pattern is not an
    error. The failure is only raised when the bytes are neither JSON nor a
    command capture (the caller grades command text before it gets here).
    """
    try:
        return extract_json_from_targz(raw_bytes)
    except TarGzExtractionError:
        text = raw_bytes.decode("utf-8", errors="replace").strip()
        if text.startswith("{") or text.startswith("["):
            try:
                payload = json.loads(text)
            except json.JSONDecodeError as exc:
                raise TarGzExtractionError(
                    "This file is not collector JSON and does not contain diagnostic command sections. "
                    "The file name does not need to match a pattern."
                ) from exc
            if isinstance(payload, dict):
                return payload
        raise TarGzExtractionError(
            "This file is not collector JSON and does not contain diagnostic command sections "
            "(##### markers). The file name does not need to match a pattern."
        )


def extract_json_from_targz(raw_bytes: bytes) -> Dict[str, Any]:
    """Open a .tar.gz in memory and return the parsed contents of the
    single JSON file inside it."""
    try:
        with tarfile.open(fileobj=io.BytesIO(raw_bytes), mode="r:gz") as tar:
            json_members = [
                m for m in tar.getmembers()
                if m.isfile()
                   and m.name.lower().endswith(".json")
                   # Exclude macOS AppleDouble metadata files (._filename.json)
                   # and __MACOSX directory entries  -  both are automatically
                   # added by tar/zip on macOS alongside the real file, not
                   # actual content. Without this filter, a macOS-built
                   # archive can have its "real" JSON member listed AFTER
                   # the ._-prefixed shadow file, causing the shadow file's
                   # binary resource-fork data to be picked up and fail to
                   # parse as JSON.
                   and not os.path.basename(m.name).startswith("._")
                   and "__MACOSX" not in m.name
            ]
            if not json_members:
                raise TarGzExtractionError("Archive does not contain a .json file.")
            # If multiple JSON files somehow exist, take the first  -  this
            # schema is designed around a single-file payload.
            member = json_members[0]
            extracted = tar.extractfile(member)
            if extracted is None:
                raise TarGzExtractionError(f"Could not read '{member.name}' from archive.")
            content = extracted.read()
    except tarfile.TarError as exc:
        raise TarGzExtractionError(f"{_TAR_OPEN_ERROR} {exc}") from exc

    try:
        return json.loads(content)
    except json.JSONDecodeError as exc:
        raise TarGzExtractionError(f"Archive's JSON file is not valid JSON: {exc}") from exc


def preview_stored_bytes(raw_bytes: bytes) -> Dict[str, Any]:
    """Build the eye-icon preview for one stored upload.

    ``.tar.gz`` and ``.tgz`` archives still yield the extracted JSON object.
    Detection follows the bytes, not the file name: a gzip header is opened
    as an archive, and everything else is raw JSON or plain command text.
    A name such as ``aix-snapit.aix-lab-01_22-04-2025 copy`` is therefore
    never passed to ``tarfile``.

    Returns ``{"format": "json"|"text", "content": ...}``. ``content`` is the
    parsed object for JSON and the decoded string for text.
    """
    if raw_bytes.startswith(_GZIP_MAGIC):
        try:
            return {"format": "json", "content": extract_json_from_targz(raw_bytes)}
        except TarGzExtractionError as exc:
            # A real tar opened, then failed (no JSON, invalid JSON). Keep
            # that error so archive preview behaves as before. A gzip layer
            # that is not a tar  -  raw text or JSON stored compressed  -  falls
            # through to the plain preview.
            if not str(exc).startswith(_TAR_OPEN_ERROR):
                raise
            inner = _gunzip(raw_bytes)
            if inner is None or _looks_like_tar(inner):
                raise
            return _preview_plain(inner)
    return _preview_plain(raw_bytes)


def _gunzip(raw_bytes: bytes) -> bytes | None:
    try:
        return gzip.decompress(raw_bytes)
    except OSError:
        return None


def _looks_like_tar(data: bytes) -> bool:
    return len(data) >= 262 and data[257:262] == b"ustar"


def _preview_plain(raw_bytes: bytes) -> Dict[str, Any]:
    """Raw JSON is parsed. Everything else is UTF-8 text (invalid bytes replaced)."""
    text = raw_bytes.decode("utf-8", errors="replace")
    if text.startswith("\ufeff"):
        text = text[1:]
    sample = text.lstrip()
    if sample.startswith("{") or sample.startswith("["):
        try:
            payload = json.loads(sample)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, (dict, list)):
            return {"format": "json", "content": payload}
    return {"format": "text", "content": text}


def _derive_overall_status(summary: dict, findings: List[dict] | None = None) -> str:
    """Status comes from the findings, then the summary counts, then the label.

    An explicit ``healthy`` label must not hide critical findings or counts.
    """
    evidence = [canonical_severity(f.get("severity")) for f in (findings or [])]
    summary_critical = int(summary.get("critical", summary.get("critical_findings", 0)) or 0)
    summary_warning = int(summary.get("warning", summary.get("warning_findings", 0)) or 0)
    summary_high = int(summary.get("high", 0) or 0)
    if summary_critical > 0:
        evidence.append("critical")
    if summary_warning > 0 or summary_high > 0:
        evidence.append("warning")
    derived = worst_severity(evidence)
    if derived in ("critical", "warning"):
        return derived
    explicit = canonical_severity(summary.get("overall_status"))
    if explicit in ("critical", "warning", "healthy"):
        return explicit
    return "healthy"


def _compute_health_score(findings: List[dict]) -> int:
    """Provisional score until threshold evaluation replaces it.

    The number sits in the same band as the worst finding, instead of a
    flat point deduction that drifts away from the severity.
    """
    score = 100
    for finding in findings:
        severity = canonical_severity(finding.get("severity"))
        if severity == "critical":
            score = min(score, 39)
        elif severity == "warning":
            score = min(score, 69)
    return score


def _json_ip_address(system: Dict[str, Any]) -> Any:
    """IP address a collector JSON reports for the machine, if it has one."""
    for key in ("ip_address", "ip", "ipv4"):
        value = system.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, list) and value:
            items = [str(v).strip() for v in value if str(v).strip()]
            if items:
                return ", ".join(items)
    return None


def parse_diagnostic_json(
        payload: Dict[str, Any],
        filename_machine_id: str,
        collected_at: datetime,
) -> Dict[str, Any]:
    """Map the universal diagnostic JSON schema into the same result
    shape analyze_file() already expects from the old parser framework,
    so downstream code (asset_sync, the frontend) needs no changes.
    """
    # Schema v2 uses `machine`; v1 used `system`. Support both during rollout.
    system = payload.get("machine", {}) or payload.get("system", {}) or {}
    summary = payload.get("summary", {}) or {}
    findings = payload.get("findings", []) or []

    # Hostname/machine_id consistency check  -  a soft flag, not a hard
    # failure, per product direction. The asset was already matched via
    # the filename's machine_id at upload time; a hard failure only
    # happens when THAT lookup finds no asset at all (handled by the
    # caller, before this function is ever reached).
    json_machine_id = payload.get("machine_id") or system.get("id") or system.get("machine_id") or system.get("hostname")
    hostname_mismatch = bool(json_machine_id and json_machine_id != filename_machine_id)
    hostname_mismatch_detail = (
        f"Filename indicates machine '{filename_machine_id}', but the "
        f"uploaded file's own data reports '{json_machine_id}'."
        if hostname_mismatch else None
    )

    overall_status = _derive_overall_status(summary, findings)
    # The collector score is kept inside summary for reference. The headline
    # score is computed here and then replaced by threshold evaluation.
    overall_health_score = _compute_health_score(findings)

    health_checks = [
        {
            "check_name": f.get("type", "finding"),
            "status": f.get("severity", "info"),
            "score": None,
            "message": f.get("message", ""),
            "details": {"resource": f.get("resource")} if f.get("resource") else {},
        }
        for f in findings
    ]

    # `date` is what sync_asset_from_analysis reads to determine which
    # output file is the most-recently-GENERATED one for an asset  -  using
    # the filename's own strict timestamp rather than the JSON's
    # collection_time_raw, which is explicit free text (e.g. "Wed Apr 30
    # 00:00:00 GMT 2025") not guaranteed to be machine-parseable.
    #
    # hostname/os_level are duplicated here at the TOP level (in addition
    # to living inside `system`) because the results page reads
    # metrics.hostname / metrics.os_level directly, not metrics.system.*.
    #
    # groups: one MetricGroup per top-level analytics.* key (lpar,
    # paging_space, filesystems, etc.), using raw_data so the existing
    # RawDataRenderer on the results page can display it  -  no new
    # frontend rendering code needed for this to show up sensibly.
    analytics = payload.get("analytics", {}) or {}
    categories = canonical_categories(payload.get("categories", {}) or {})
    for finding in findings:
        if isinstance(finding, dict) and finding.get("category"):
            finding["category"] = normalize_category_key(str(finding["category"]))

    # Schema v2 categories are the canonical dashboard contract. Convert each
    # category to the legacy `groups` shape as a compatibility layer for pages
    # that have not yet migrated, while preserving the full category object.
    # Plain values (a state string, a list, a number) are kept. Dropping them
    # made the analysis page look like the file held fewer metrics than it does.
    if categories:
        groups = []
        for key, category in categories.items():
            metric_rows = []
            raw_metrics = category.get("metrics", {}) if isinstance(category, dict) else {}
            if not isinstance(raw_metrics, dict):
                raw_metrics = {}
            for metric_name, metric in raw_metrics.items():
                if isinstance(metric, dict):
                    metric_rows.append({
                        "metric_name": metric_name,
                        "name": metric_name.replace("_", " ").title(),
                        "value": metric.get("value"),
                        "unit": metric.get("unit", ""),
                        "severity": metric.get("severity", category.get("status", "not_assessed")),
                        "threshold_warning": metric.get("threshold_warning"),
                        "threshold_critical": metric.get("threshold_critical"),
                    })
                else:
                    metric_rows.append({
                        "metric_name": metric_name,
                        "name": metric_name.replace("_", " ").title(),
                        "value": metric,
                        "unit": "",
                        "severity": "not_assessed",
                    })
            groups.append({
                "group_name": key,
                "severity": category.get("status", "not_assessed") if isinstance(category, dict) else "not_assessed",
                "summary": f"{category.get('coverage', 'none') if isinstance(category, dict) else 'partial'} coverage",
                "metrics": metric_rows,
                "raw_data": category,
            })
    else:
        groups = [
            {"group_name": key, "raw_data": value if isinstance(value, dict) else {"value": value}}
            for key, value in analytics.items()
        ]

    parsed_metrics = {
        "date": collected_at.isoformat(),
        "schema_version": payload.get("schema_version"),
        "machine_id": json_machine_id,
        "hostname": system.get("hostname"),
        "os_type": system.get("os"),
        "os_level": system.get("oslevel"),
        "ip_address": _json_ip_address(system),
        "parse_duration_ms": None,
        "system": system,
        "summary": summary,
        "analytics": analytics,
        "categories": categories,
        "groups": groups,
        "hostname_mismatch": hostname_mismatch,
        "hostname_mismatch_detail": hostname_mismatch_detail,
    }

    # The results page renders raw_sections as Record<string, string>  - 
    # each value goes straight into a <pre>{content}</pre>. Passing the
    # nested payload directly (objects/arrays as values) crashes React
    # ("Objects are not valid as a React child"). JSON-stringifying each
    # top-level section keeps the same "expandable raw output" UI working
    # without needing frontend changes.
    raw_sections = {
        key: json.dumps(value, indent=2, default=str)
        for key, value in payload.items()
        if key not in ("findings",)  # findings are shown via health_checks already
    }

    return {
        "os_type": (system.get("os") or "unknown").upper(),
        "parser_used": f"json_schema_v{payload.get('schema_version', '1.0')}",
        "parsed_metrics": parsed_metrics,
        "overall_health_score": overall_health_score,
        "overall_status": overall_status,
        "health_checks": health_checks,
        "raw_sections": raw_sections,
        "hostname_mismatch": hostname_mismatch,
        "hostname_mismatch_detail": hostname_mismatch_detail,
        "findings": findings,  # passed through for alert creation by the caller
    }