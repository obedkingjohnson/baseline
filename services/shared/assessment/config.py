"""Runtime configuration for one assessment.

Rulebook numbers are the defaults. A platform admin can replace a check's
Moderate and Critical boundaries, turn a check off, and choose which grades
fail the percentage and which grades open an alert. Site inputs and the
VIOS support table start at the rulebook values.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any


RULEBOOK_VERSION = "4.1"
RULEBOOK_DATE = "2026-11-07"

# A8 site inputs. None means "do not grade that comparison until an admin sets it".
DEFAULT_SITE: dict[str, Any] = {
    "recommended_os": {
        "7200": "7200-05-07-2538",
        "7300": "7300-03-03-2538",
    },
    "maxuproc_minimum": None,
    "rootvg_filesystems": ["/", "/var", "/tmp"],
    "min_ntp_servers": 1,
    "min_nameservers": 2,
    "dedicated_keep_idle": False,
    "workload_profile": "default",
    "large_page_application": False,
    "network_profile": "LAN",
    "udp_heavy": False,
    "security_profile": "IBM",
    "host_is_router": False,
    "regulated_system": False,
    "paging_min_gb": 30,
    "counter_low_max": 999,
    "counter_moderate_max": 99999,
    "shared_disks": [],
}

# VIO-01. 4.1.0 fixes end 30 November 2026. Later 4.1 dates are the rulebook's estimates.
DEFAULT_VIOS_SUPPORT: list[dict[str, Any]] = [
    {"stream": "3.1.4", "end_of_fix_support": "2026-04-30", "estimated": False},
    {"stream": "4.1.0", "end_of_fix_support": "2026-11-30", "estimated": False},
    {"stream": "4.1.1", "end_of_fix_support": "2027-12-31", "estimated": True},
    {"stream": "4.1.2", "end_of_fix_support": "2028-12-31", "estimated": True},
]


def default_settings_payload() -> dict[str, Any]:
    return {
        "rulebook_version": RULEBOOK_VERSION,
        "fail_grades": ["Critical", "Moderate"],
        "alert_grades": ["Critical", "Moderate"],
        "enabled": {},
        "thresholds": {},
        "site": DEFAULT_SITE,
    }


@dataclass
class AssessmentConfig:
    enabled: dict[str, bool] = field(default_factory=dict)
    thresholds: dict[str, dict[str, Any]] = field(default_factory=dict)
    fail_grades: frozenset[str] = field(default_factory=lambda: frozenset({"Critical", "Moderate"}))
    alert_grades: frozenset[str] = field(default_factory=lambda: frozenset({"Critical", "Moderate"}))
    site: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_SITE))
    vios_support: list[dict[str, Any]] = field(default_factory=lambda: list(DEFAULT_VIOS_SUPPORT))
    assessed_on: date | None = None
    partner_text: str = ""
    scratch: dict[str, Any] = field(default_factory=dict)

    def is_enabled(self, check_id: str) -> bool:
        return bool(self.enabled.get(check_id, True))

    def boundary(self, check_id: str, key: str, field_name: str, default: float | None) -> float | None:
        """Admin override for one Moderate or Critical boundary, else the rulebook default."""
        node = (self.thresholds.get(check_id) or {}).get(key) or {}
        if field_name in node and node[field_name] is not None:
            return float(node[field_name])
        return default

    def counter_bounds(self, check_id: str) -> tuple[int, int]:
        """Return (moderate_from, critical_from). Values at or above the bound take that grade."""
        low_max = int(self.site.get("counter_low_max", 999))
        mod_max = int(self.site.get("counter_moderate_max", 99999))
        moderate_from = self.boundary(check_id, "counter", "moderate", float(low_max + 1))
        critical_from = self.boundary(check_id, "counter", "critical", float(mod_max + 1))
        return int(moderate_from if moderate_from is not None else low_max + 1), int(
            critical_from if critical_from is not None else mod_max + 1
        )

    def vios_end(self, version: str) -> date | None:
        """Longest matching stream prefix, e.g. 3.1.4.31 -> 3.1.4."""
        match = None
        for row in self.vios_support:
            stream = str(row.get("stream") or "")
            if version == stream or version.startswith(stream + "."):
                if match is None or len(stream) > len(match[0]):
                    match = (stream, row)
        if not match:
            return None
        raw = str(match[1].get("end_of_fix_support") or "")
        try:
            return datetime.strptime(raw[:10], "%Y-%m-%d").date()
        except ValueError:
            return None


# Stored on the asset, not in the global site dict. A ticked-off category or
# check is graded and then left out of the percentage, like a disabled check.
_ASSET_ONLY = frozenset({"excluded_categories", "excluded_checks"})


def apply_asset_exclusions(enabled: dict[str, bool], asset_inputs: dict[str, Any] | None) -> dict[str, bool]:
    """Turn off every check in an excluded category, plus any excluded check id.

    A check the platform already disabled stays off when the asset list is cleared.
    """
    from services.shared.assessment.catalog import CHECKS, ui_category

    chosen = dict(enabled)
    if not asset_inputs:
        return chosen
    categories = {str(item) for item in (asset_inputs.get("excluded_categories") or [])}
    check_ids = {str(item) for item in (asset_inputs.get("excluded_checks") or [])}
    for spec in CHECKS:
        ui_key = ui_category(spec["id"], spec["category"])
        if spec["id"] in check_ids or ui_key in categories or spec["category"] in categories:
            chosen[spec["id"]] = False
    return chosen


def config_from_payload(payload: dict[str, Any] | None, *, assessed_on: date | None = None,
                        partner_text: str = "", vios_support: list[dict[str, Any]] | None = None,
                        asset_inputs: dict[str, Any] | None = None) -> AssessmentConfig:
    data = default_settings_payload()
    for key, value in (payload or {}).items():
        if key in data and value is not None:
            data[key] = value
    site = dict(DEFAULT_SITE)
    site.update(data.get("site") or {})
    if asset_inputs:
        # Per-asset values replace the same keys. recommended_os is merged one release at a time.
        for key, value in asset_inputs.items():
            if key in _ASSET_ONLY:
                continue
            if key == "recommended_os" and isinstance(value, dict):
                merged = dict(site.get("recommended_os") or {})
                merged.update(value)
                site["recommended_os"] = merged
            else:
                site[key] = value
    enabled = {str(k): bool(v) for k, v in (data.get("enabled") or {}).items()}
    return AssessmentConfig(
        enabled=apply_asset_exclusions(enabled, asset_inputs),
        thresholds=dict(data.get("thresholds") or {}),
        fail_grades=frozenset(data.get("fail_grades") or ["Critical", "Moderate"]),
        alert_grades=frozenset(data.get("alert_grades") or ["Critical", "Moderate"]),
        site=site,
        vios_support=list(vios_support if vios_support is not None else DEFAULT_VIOS_SUPPORT),
        assessed_on=assessed_on,
        partner_text=partner_text or "",
    )
