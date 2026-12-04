"""One payload for the Dashboard and Health Analytics, instead of two calls per asset."""
from __future__ import annotations

from services.shared.health_catalog import canonical_categories, summarise_scores
from services.shared.health_scoring import canonical_severity, health_grade_from


def _counted_score(row: dict):
    """A stored 0 with status not_assessed is not a health percentage."""
    status = str(row.get("overall_status") or "").strip().lower().replace("-", " ").replace("_", " ")
    if status in {"", "not assessed", "unknown"}:
        return None
    score = row.get("overall_health_score")
    if score is None:
        return None
    try:
        return int(score)
    except (TypeError, ValueError):
        return None


def _generated(row: dict) -> str:
    from services.shared.assessment.identity import choose_collected_at
    parsed = row.get("parsed_metrics") or {}
    chosen = choose_collected_at(
        parsed.get("date") if isinstance(parsed, dict) else None,
        row.get("completed_at"),
    )
    if chosen is not None:
        return chosen.isoformat()
    completed = row.get("completed_at")
    return completed.isoformat() if hasattr(completed, "isoformat") else str(completed or "")


def _plain(text: str) -> str:
    return " ".join(text.replace(" - ", ", ").replace("–", ", ").split())


def _shown(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _checks(parsed: dict) -> list[dict]:
    """Collected rulebook checks, in the same shape as the Health Checks cards."""
    assessment = parsed.get("assessment") if isinstance(parsed.get("assessment"), dict) else {}
    rank = {"Critical": 0, "Moderate": 1, "Low": 2, "Info": 3, "Pass": 4}
    cards = []
    for check in assessment.get("checks") or []:
        if not isinstance(check, dict) or check.get("enabled") is False:
            continue
        grade = str(check.get("grade") or "")
        if not check.get("collected") or grade in ("", "Not collected"):
            continue
        issues = [item for item in (check.get("issues") or []) if isinstance(item, dict)]
        issues.sort(key=lambda item: rank.get(str(item.get("grade")), 9))
        lead = next((item for item in issues if item.get("grade") == grade and grade != "Pass"), None)
        if lead is None:
            lead = next((item for item in issues if item.get("grade") not in (None, "", "Pass")), None)
        if lead:
            measured = " ".join(
                _shown(lead.get(key))
                for key in ("object", "attribute", "value")
                if lead.get(key) not in (None, "")
            )
            interpretation = _plain(str(lead.get("interpretation") or ""))
            reason = f"{measured}. {interpretation}".strip(". ") if measured else interpretation
        elif grade == "Pass":
            reason = "Within the healthy range."
        elif grade == "Info":
            reason = _plain(str((issues[0] if issues else {}).get("interpretation") or "Recorded for information. It does not change the score."))
        else:
            reason = ""
        cards.append({
            "check_id": check.get("check_id"),
            "title": check.get("title") or "",
            "grade": grade,
            "reason": _plain(reason),
        })
    cards.sort(key=lambda card: rank.get(card["grade"], 9))
    return cards


def _findings(row: dict, categories: dict) -> list[dict]:
    out = []
    for cat in categories.values():
        if isinstance(cat, dict):
            for finding in cat.get("findings") or []:
                if isinstance(finding, dict):
                    out.append(finding)
    if out:
        return out
    for check in row.get("health_checks") or []:
        if not isinstance(check, dict):
            continue
        details = check.get("details") if isinstance(check.get("details"), dict) else {}
        grade = str(details.get("grade") or "").lower()
        severity = canonical_severity(check.get("severity") or check.get("status"))
        if severity not in ("warning", "critical") and grade not in ("low", "moderate", "critical"):
            continue
        out.append({
            "severity": severity,
            "message": check.get("message") or check.get("check_name") or "Finding",
            "category": (check.get("details") or {}).get("category") if isinstance(check.get("details"), dict) else check.get("category"),
        })
    return out


def _with_display_grades(categories: dict) -> dict:
    """Keep Moderate and Low as their own buckets. Legacy warning/healthy still map."""
    out = {}
    for key, category in categories.items():
        if not isinstance(category, dict):
            out[key] = category
            continue
        copied = dict(category)
        copied["display_grade"] = health_grade_from(copied.get("status"), copied.get("rulebook_grade") or copied.get("grade"))
        out[key] = copied
    return out


def build_estate_summary(assets: list[dict], analyses: list[dict]) -> dict:
    """Latest category evidence per asset, plus one history point per file."""
    by_asset: dict[str, list[dict]] = {}
    for row in analyses:
        by_asset.setdefault(str(row.get("asset_id")), []).append(dict(row))

    items = []
    for asset in assets:
        aid = str(asset.get("id"))
        rows = sorted(by_asset.get(aid, []), key=_generated)
        latest = rows[-1] if rows else None
        parsed = (latest or {}).get("parsed_metrics") or {}
        if not isinstance(parsed, dict):
            parsed = {}
        categories = _with_display_grades(canonical_categories(parsed.get("categories") or {}))
        history = []
        seen_day: dict[str, dict] = {}
        for row in rows:
            stamp = _generated(row)
            day = stamp[:10]
            counted = _counted_score(row)
            if counted is None:
                continue
            point = {
                "day": day,
                "timestamp": stamp,
                "score": counted,
            }
            # Latest file that day, so a repeated upload does not count twice.
            seen_day[day] = point
        history = [seen_day[day] for day in sorted(seen_day)]
        score = None if latest is None else _counted_score(latest)
        items.append({
            "id": aid,
            "hostname": asset.get("hostname"),
            "tenant_id": str(asset.get("tenant_id") or ""),
            "machine_id": asset.get("machine_id"),
            "os_version": asset.get("os_version"),
            "system_type": asset.get("system_type"),
            "overall_score": score,
            "overall_status": None if latest is None else latest.get("overall_status"),
            "generated_at": _generated(latest) if latest else None,
            "upload_id": None if latest is None else str(latest.get("upload_id") or ""),
            "input_kind": (parsed.get("assessment") or {}).get("input_kind") if isinstance(parsed.get("assessment"), dict) else None,
            "rulebook_grade": (parsed.get("assessment") or {}).get("host_grade") if isinstance(parsed.get("assessment"), dict) else None,
            "health_grade": "not_assessed" if latest is None else health_grade_from(
                latest.get("overall_status"),
                (parsed.get("assessment") or {}).get("host_grade") if isinstance(parsed.get("assessment"), dict) else None,
            ),
            "categories": categories,
            "checks": _checks(parsed),
            "findings": _findings(latest or {}, categories) if latest else [],
            "history": history,
        })
    scores = summarise_scores([item["overall_score"] for item in items])
    return {"assets": items, "worst_score": scores["worst_score"], "average_score": scores["average_score"], "analysed_count": scores["count"]}
