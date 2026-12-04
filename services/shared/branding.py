"""Per-client report branding. Missing settings keep the current navy and teal look."""
from __future__ import annotations

import base64
import re

DEFAULT_PRIMARY = "#1C1917"
DEFAULT_ACCENT = "#171717"
MAX_LOGO_BYTES = 400_000
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_KINDS = {"image/png", "image/jpeg", "image/svg+xml", "image/webp"}


def branding_key(client_id: str) -> str:
    return f"branding:client:{client_id}"


def _color(value: object, default: str) -> str:
    text = str(value or "").strip()
    return text.upper() if _HEX.match(text) else default


def normalise_branding(stored: dict | None, client_id: str = "") -> dict:
    stored = stored or {}
    logo = stored.get("logo_data_uri") or None
    primary = _color(stored.get("primary_color"), DEFAULT_PRIMARY)
    accent = _color(stored.get("accent_color"), DEFAULT_ACCENT)
    colors_default = primary == DEFAULT_PRIMARY and accent == DEFAULT_ACCENT
    return {
        "client_id": client_id,
        "logo_data_uri": logo,
        "primary_color": primary,
        "accent_color": accent,
        "using_default": not logo and colors_default,
    }


def validate_logo(data_uri: str | None) -> str | None:
    """Accept a small PNG, JPEG, SVG or WebP data URI. Empty clears the logo."""
    if data_uri is None or data_uri == "":
        return None
    if not isinstance(data_uri, str) or ";base64," not in data_uri:
        raise ValueError("Logo must be a PNG, JPEG, SVG or WebP image.")
    header, _, encoded = data_uri.partition(";base64,")
    kind = header[5:] if header.startswith("data:") else ""
    if kind not in _KINDS:
        raise ValueError("Logo must be a PNG, JPEG, SVG or WebP image.")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except Exception as exc:
        raise ValueError("Logo data is not valid base64.") from exc
    if len(raw) > MAX_LOGO_BYTES:
        raise ValueError("Logo must be 400 KB or smaller.")
    return f"data:{kind};base64,{encoded}"


def brand_css(branding: dict | None) -> str:
    """Extra CSS only when the client chose colours other than navy and teal."""
    branding = branding or {}
    primary = _color(branding.get("primary_color"), DEFAULT_PRIMARY)
    accent = _color(branding.get("accent_color"), DEFAULT_ACCENT)
    if primary == DEFAULT_PRIMARY and accent == DEFAULT_ACCENT:
        return ""
    return (
        f".hero{{background:{primary};border-bottom-color:{accent}}}"
        f".meta strong{{color:{accent}}}"
        f".bar>span{{background:{accent}}}"
    )
