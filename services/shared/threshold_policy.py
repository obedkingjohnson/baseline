"""One threshold lookup for the evaluator and the Thresholds tab.

Precedence, later wins:
  global system default -> tenant system default ->
  global asset override -> tenant asset override.

System-type text such as "AIX 7.2" resolves to the settings key "AIX"
before the exact text is tried, matching ``system_type_candidates``.
"""
from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

from services.shared.health_catalog import normalize_category_key
from services.shared.health_scoring import (
    DEFAULT_CRITICAL_BELOW,
    DEFAULT_WARNING_BELOW,
    system_type_candidates,
)


def threshold_key(scope: str, tenant: str, subject: str) -> str:
    return f"thresholds:{scope}:{tenant or 'default'}:{subject.strip().upper()}"


async def load_setting(session: Any, key: str) -> dict | None:
    from sqlalchemy import text
    try:
        value = (await session.execute(
            text("SELECT value FROM system_settings WHERE key=:key"), {"key": key},
        )).scalar_one_or_none()
        if not value:
            return None
        return value if isinstance(value, dict) else json.loads(value)
    except Exception:
        return None


def _metric_map(bundle: dict, origin: str) -> dict[tuple[str, str], dict]:
    out: dict[tuple[str, str], dict] = {}
    for cat in bundle.get("categories", []) or []:
        ckey = normalize_category_key(cat.get("category"))
        for metric in cat.get("metrics", []) or []:
            name = metric.get("metric_name")
            if ckey and name:
                out[(ckey, name)] = {**metric, "origin": origin}
    return out


async def _first_bundle(session: Any, scope: str, tenant: str, names: list[str]) -> dict:
    for name in names:
        loaded = await load_setting(session, threshold_key(scope, tenant, name))
        if loaded:
            return loaded
    return {}


async def resolve_policy(
    session: Any,
    *,
    asset_id: str,
    tenant_id: str | None,
    system_type: str,
    os_version: str | None = None,
) -> dict:
    """Effective thresholds, with an origin on every saved metric."""
    tenant = tenant_id or "default"
    names = system_type_candidates(system_type, os_version)

    global_defaults = await _first_bundle(session, "system", "global", names)
    tenant_defaults = await _first_bundle(session, "system", tenant, names) if tenant != "global" else {}
    global_override = await load_setting(session, threshold_key("asset", "global", asset_id)) or {}
    tenant_override = await load_setting(session, threshold_key("asset", tenant, asset_id)) or {}

    base = deepcopy(global_defaults)
    if tenant_defaults:
        base.update({k: v for k, v in tenant_defaults.items() if k != "categories"})

    merged: dict[tuple[str, str], dict] = {}
    for origin, bundle in (
        ("global_default", global_defaults),
        ("tenant_default", tenant_defaults),
        ("asset_override", global_override),
        ("asset_override", tenant_override),
    ):
        if bundle:
            merged.update(_metric_map(bundle, origin))

    chosen_override = tenant_override or global_override
    if chosen_override:
        source = "asset_override"
    elif tenant_defaults:
        source = "tenant_default"
    elif global_defaults:
        source = "global_default"
    else:
        source = "unset"

    overall_warning = chosen_override.get(
        "overall_warning_score", base.get("overall_warning_score", DEFAULT_WARNING_BELOW),
    )
    overall_critical = chosen_override.get(
        "overall_critical_score", base.get("overall_critical_score", DEFAULT_CRITICAL_BELOW),
    )
    overall_low = chosen_override.get(
        "overall_low_score", base.get("overall_low_score", 85),
    )
    system_bundle = tenant_defaults or global_defaults
    return {
        "overall_warning_score": float(overall_warning),
        "overall_critical_score": float(overall_critical),
        "overall_low_score": float(overall_low),
        "metrics": merged,
        "source": source,
        "system_bundle": system_bundle,
        "override_bundle": chosen_override,
    }
