"""Licensee customisation that does not belong to one client.

Branding, grade labels, notification copy, onboarding and report templates are
pure data. Callers persist the dictionaries this module returns.
"""
from __future__ import annotations

import json
import re
from html import escape
from typing import Any

from services.shared.branding import validate_logo

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

WORKSPACE_DEFAULTS: dict[str, Any] = {
    "name": "Baseline",
    "address": "",
    "timezone": "UTC",
    "date_format": "YYYY-MM-DD",
    "locale": "en",
    "product_name": "Baseline",
    "login_title": "Welcome back",
    "login_text": "Sign in to your account",
    "email_sender_name": "Baseline",
    "email_footer": "This message was sent automatically. Please do not reply.",
    "primary_color": "#171717",
    "accent_color": "#1F2937",
    "logo_light_data_uri": None,
    "logo_dark_data_uri": None,
    "favicon_data_uri": None,
}

PUBLIC_WORKSPACE_KEYS = (
    "product_name", "login_title", "login_text", "primary_color", "accent_color",
    "logo_light_data_uri", "logo_dark_data_uri", "favicon_data_uri",
)

# Not assessed and Informational are never scored, whatever the form sends.
_UNSCORED = {"Not assessed", "Informational"}

DEFAULT_GRADES: list[dict[str, Any]] = [
    {"key": "Critical", "label": "Critical", "color": "#B91C1C", "scored": True},
    {"key": "Moderate", "label": "Moderate", "color": "#B45309", "scored": True},
    {"key": "Low", "label": "Low", "color": "#A16207", "scored": True},
    {"key": "Pass", "label": "Pass", "color": "#047857", "scored": True},
    {"key": "Not assessed", "label": "Not assessed", "color": "#57534E", "scored": False},
    {"key": "Informational", "label": "Informational", "color": "#44403C", "scored": False},
]

REPORT_SECTIONS = [
    {"id": "cover", "title": "Cover"},
    {"id": "summary", "title": "Summary"},
    {"id": "findings", "title": "Findings"},
    {"id": "assets", "title": "Assets"},
    {"id": "recommendations", "title": "Recommendations"},
    {"id": "appendix", "title": "Appendix"},
]

NOTIFICATION_DEFAULTS: dict[str, Any] = {
    "email": {
        "alert_subject": "{{product_name}} alert: {{asset}} is {{grade}}",
        "alert_body": "{{asset}} for {{client_name}} is {{grade}}. Open Baseline to review the finding.",
        "report_subject": "{{product_name}} report for {{client_name}}",
        "report_body": "The report for {{client_name}} on {{date}} is attached. Overall score: {{score}}.",
    },
    "sms": {
        "alert_body": "{{product_name}}: {{asset}} is {{grade}}.",
    },
    "whatsapp": {
        "alert_body": "{{product_name}}: {{asset}} ({{client_name}}) is {{grade}}.",
    },
}

ONBOARDING_DEFAULTS = {
    "dismissed": False,
    "steps": {"branding": False, "rulebook": False, "client": False, "upload": False},
}

CUSTOM_FIELD_TARGETS = ("client", "asset")
_FIELD_TYPES = {"text", "number", "date", "select"}


def _color(value: object, default: str) -> str:
    text = str(value or "").strip()
    return text.upper() if _HEX.match(text) else default


def _text(value: object, default: str, limit: int = 400) -> str:
    text = str(value if value is not None else default).replace("\u2014", " - ").strip()
    return text[:limit] if text else default


def normalise_workspace(stored: dict | None) -> dict[str, Any]:
    stored = stored or {}
    out = dict(WORKSPACE_DEFAULTS)
    out["name"] = _text(stored.get("name"), WORKSPACE_DEFAULTS["name"], 200)
    out["address"] = _text(stored.get("address"), "", 500)
    out["timezone"] = _text(stored.get("timezone"), "UTC", 64)
    out["date_format"] = _text(stored.get("date_format"), "YYYY-MM-DD", 32)
    out["locale"] = _text(stored.get("locale"), "en", 16)
    out["product_name"] = _text(stored.get("product_name"), "Baseline", 80)
    out["login_title"] = _text(stored.get("login_title"), WORKSPACE_DEFAULTS["login_title"], 120)
    out["login_text"] = _text(stored.get("login_text"), WORKSPACE_DEFAULTS["login_text"], 300)
    out["email_sender_name"] = _text(stored.get("email_sender_name"), "Baseline", 80)
    out["email_footer"] = _text(stored.get("email_footer"), WORKSPACE_DEFAULTS["email_footer"], 500)
    out["primary_color"] = _color(stored.get("primary_color"), WORKSPACE_DEFAULTS["primary_color"])
    out["accent_color"] = _color(stored.get("accent_color"), WORKSPACE_DEFAULTS["accent_color"])
    for key in ("logo_light_data_uri", "logo_dark_data_uri", "favicon_data_uri"):
        out[key] = validate_logo(stored.get(key))
    return out


def public_workspace(stored: dict | None) -> dict[str, Any]:
    full = normalise_workspace(stored)
    return {key: full[key] for key in PUBLIC_WORKSPACE_KEYS}


def normalise_grades(stored: list | None) -> list[dict[str, Any]]:
    by_key = {row["key"]: dict(row) for row in DEFAULT_GRADES}
    for item in stored or []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "")
        if key not in by_key:
            continue
        row = by_key[key]
        row["label"] = _text(item.get("label"), row["label"], 40)
        row["color"] = _color(item.get("color"), row["color"])
        row["scored"] = False if key in _UNSCORED else bool(item.get("scored", row["scored"]))
    return [by_key[row["key"]] for row in DEFAULT_GRADES]


def grade_label(grades: list[dict[str, Any]], key: str) -> str:
    for row in grades:
        if row["key"] == key:
            return str(row["label"])
    return key


def render_variables(template: str, variables: dict[str, Any] | None) -> str:
    values = {str(k): "" if v is None else str(v) for k, v in (variables or {}).items()}

    def replace(match: re.Match[str]) -> str:
        return values.get(match.group(1).strip(), "")

    return re.sub(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}", replace, template or "")


def normalise_notifications(stored: dict | None) -> dict[str, Any]:
    stored = stored or {}
    out: dict[str, Any] = {}
    for channel, defaults in NOTIFICATION_DEFAULTS.items():
        incoming = stored.get(channel) if isinstance(stored.get(channel), dict) else {}
        out[channel] = {key: _text(incoming.get(key), value, 500) for key, value in defaults.items()}
    return out


def normalise_onboarding(stored: dict | None, *, signals: dict[str, bool] | None = None) -> dict[str, Any]:
    stored = stored or {}
    steps = dict(ONBOARDING_DEFAULTS["steps"])
    incoming = stored.get("steps") if isinstance(stored.get("steps"), dict) else {}
    for key in steps:
        steps[key] = bool(incoming.get(key)) or bool((signals or {}).get(key))
    return {"dismissed": bool(stored.get("dismissed")), "steps": steps}


def normalise_custom_fields(stored: dict | None) -> dict[str, list[dict[str, Any]]]:
    stored = stored or {}
    out: dict[str, list[dict[str, Any]]] = {target: [] for target in CUSTOM_FIELD_TARGETS}
    for target in CUSTOM_FIELD_TARGETS:
        rows = stored.get(target) if isinstance(stored.get(target), list) else []
        seen: set[str] = set()
        for item in rows:
            if not isinstance(item, dict):
                continue
            key = re.sub(r"[^a-z0-9_]", "", str(item.get("key") or "").strip().lower())[:40]
            label = _text(item.get("label"), "", 60)
            kind = str(item.get("type") or "text")
            if not key or not label or key in seen or kind not in _FIELD_TYPES:
                continue
            seen.add(key)
            field = {"key": key, "label": label, "type": kind, "required": bool(item.get("required"))}
            if kind == "select":
                options = [str(opt).strip()[:40] for opt in (item.get("options") or []) if str(opt).strip()]
                field["options"] = options[:20]
            out[target].append(field)
    return out


def default_report_template(name: str = "Standard report") -> dict[str, Any]:
    return {
        "name": name,
        "cover_title": "Health report",
        "intro": "This report summarises {{client_name}} on {{date}}.",
        "conclusion": "Overall score: {{score}}.",
        "header": "{{product_name}}",
        "footer": "{{product_name}} report for {{client_name}}",
        "logo_data_uri": None,
        "primary_color": WORKSPACE_DEFAULTS["primary_color"],
        "accent_color": WORKSPACE_DEFAULTS["accent_color"],
        "sections": [{**section, "enabled": True} for section in REPORT_SECTIONS],
        "is_default": False,
        "client_id": None,
    }


def normalise_report_template(stored: dict | None, *, name: str | None = None) -> dict[str, Any]:
    base = default_report_template(name or (stored or {}).get("name") or "Report")
    stored = stored or {}
    base["name"] = _text(name or stored.get("name"), base["name"], 120)
    for key in ("cover_title", "intro", "conclusion", "header", "footer"):
        if stored.get(key) is not None:
            base[key] = _text(stored.get(key), base[key], 2000)
    base["primary_color"] = _color(stored.get("primary_color"), base["primary_color"])
    base["accent_color"] = _color(stored.get("accent_color"), base["accent_color"])
    if "logo_data_uri" in stored:
        base["logo_data_uri"] = validate_logo(stored.get("logo_data_uri"))
    base["is_default"] = bool(stored.get("is_default"))
    base["client_id"] = stored.get("client_id") or None
    enabled = {row["id"]: row["enabled"] for row in stored.get("sections") or [] if isinstance(row, dict)}
    order = [row["id"] for row in stored.get("sections") or [] if isinstance(row, dict) and row.get("id")]
    known = {section["id"]: section["title"] for section in REPORT_SECTIONS}
    sections = []
    for section_id in order + [section["id"] for section in REPORT_SECTIONS]:
        if section_id not in known or any(row["id"] == section_id for row in sections):
            continue
        sections.append({"id": section_id, "title": known[section_id], "enabled": bool(enabled.get(section_id, True))})
    base["sections"] = sections
    return base


def render_report_preview(template: dict[str, Any], variables: dict[str, Any] | None = None) -> str:
    """A short HTML preview of the cover. The same variables fill the PDF copy."""
    data = normalise_report_template(template)
    values = {
        "client_name": "Northwind Systems",
        "date": "2026-12-04",
        "score": "92",
        "product_name": "Baseline",
        **(variables or {}),
    }
    sections = "".join(
        f"<li>{section['title']}</li>" for section in data["sections"] if section["enabled"]
    )
    logo = data["logo_data_uri"] or ""
    logo_html = f'<img alt="" src="{escape(logo)}" style="height:28px"/>' if logo.startswith("data:image/") else ""

    def fill(key: str) -> str:
        return escape(render_variables(data[key], values))

    return (
        f'<article style="font-family:Plus Jakarta Sans,system-ui,sans-serif;color:#171717;background:#fff;'
        f'border:1px solid #E7E5E4;border-radius:8px;padding:28px">'
        f'<header style="display:flex;justify-content:space-between;align-items:center;'
        f'border-bottom:3px solid {escape(data["accent_color"])};padding-bottom:12px">'
        f'{logo_html}<strong>{fill("header")}</strong></header>'
        f'<h1 style="font-size:28px;letter-spacing:-0.03em;margin:24px 0 8px">{fill("cover_title")}</h1>'
        f'<p>{fill("intro")}</p>'
        f'<ol>{sections}</ol>'
        f'<p>{fill("conclusion")}</p>'
        f'<footer style="margin-top:24px;color:#44403C;font-size:12px">{fill("footer")}</footer>'
        f"</article>"
    )


def _scalar(token: str) -> Any:
    text = token.strip()
    if text in {"null", "~", ""}:
        return None
    if text == "true":
        return True
    if text == "false":
        return False
    if text.startswith(("'", '"')) and text.endswith(text[0]) and len(text) >= 2:
        return text[1:-1]
    if text.startswith("{") or text.startswith("["):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
    try:
        if re.fullmatch(r"-?\d+", text):
            return int(text)
        if re.fullmatch(r"-?\d+\.\d+", text):
            return float(text)
    except ValueError:
        pass
    return text


def yaml_dumps(value: Any, indent: int = 0) -> str:
    pad = " " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        lines = []
        for key, item in value.items():
            if isinstance(item, (dict, list)) and item:
                lines.append(f"{pad}{key}:")
                lines.append(yaml_dumps(item, indent + 2))
            else:
                rendered = yaml_dumps(item, 0) if not isinstance(item, (dict, list)) else ("{}" if isinstance(item, dict) else "[]")
                lines.append(f"{pad}{key}: {rendered}")
        return "\n".join(lines)
    if isinstance(value, list):
        if not value:
            return "[]"
        lines = []
        for item in value:
            if isinstance(item, (dict, list)):
                dumped = yaml_dumps(item, indent + 2)
                first, _, rest = dumped.partition("\n")
                lines.append(f"{pad}- {first.strip()}")
                if rest:
                    lines.append(rest)
            else:
                lines.append(f"{pad}- {yaml_dumps(item)}")
        return "\n".join(lines)
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    text = str(value)
    if text == "" or any(ch in text for ch in ":#{}[]&*!|>%@`'\","):
        return json.dumps(text)
    return text


def yaml_loads(text: str) -> Any:
    stripped = text.strip()
    if stripped.startswith(("{", "[")):
        return json.loads(stripped)
    lines = []
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        lines.append((len(raw) - len(raw.lstrip(" ")), raw.strip()))
    value, index = _parse_yaml(lines, 0, 0)
    if index != len(lines):
        raise ValueError("Could not read the whole YAML document.")
    return value


def _parse_yaml(lines: list[tuple[int, str]], index: int, indent: int) -> tuple[Any, int]:
    if index >= len(lines) or lines[index][0] < indent:
        return {}, index
    if lines[index][1].startswith("- "):
        items: list[Any] = []
        while index < len(lines) and lines[index][0] == indent and lines[index][1].startswith("- "):
            content = lines[index][1][2:]
            index += 1
            if content.endswith(":") and ": " not in content:
                child, index = _parse_yaml(lines, index, indent + 2)
                items.append({content[:-1].strip(): child} if not isinstance(child, dict) else {content[:-1].strip(): child})
            elif ": " in content and index < len(lines) and lines[index][0] > indent:
                key, _, rest = content.partition(":")
                nested, index = _parse_yaml(lines, index, indent + 2)
                node = {key.strip(): _scalar(rest)}
                if isinstance(nested, dict):
                    node.update(nested)
                items.append(node)
            else:
                items.append(_scalar(content))
        return items, index
    mapping: dict[str, Any] = {}
    while index < len(lines) and lines[index][0] == indent and not lines[index][1].startswith("- "):
        content = lines[index][1]
        key, _, rest = content.partition(":")
        index += 1
        if rest.strip():
            mapping[key.strip()] = _scalar(rest)
        else:
            child, index = _parse_yaml(lines, index, indent + 2)
            mapping[key.strip()] = child
    return mapping, index


def loads_document(text: str) -> Any:
    """JSON or the YAML subset used for rulebook import and export."""
    stripped = (text or "").strip()
    if not stripped:
        raise ValueError("The file is empty.")
    if stripped[0] in "{[":
        try:
            return json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError("The JSON could not be read.") from exc
    try:
        return yaml_loads(stripped)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("The YAML could not be read.") from exc
