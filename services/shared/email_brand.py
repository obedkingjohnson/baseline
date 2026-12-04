"""Branded HTML wrapper shared by every e-mail the platform sends.

Table layout with inline styles, because e-mail clients ignore most CSS. The
logo is a PNG served by nginx at ``<PUBLIC_ORIGIN>/brand/email-logo-light.png``
(SVG is not shown by many clients). Callers always send a plain-text
alternative as well.
"""

from __future__ import annotations

import os
from html import escape

NAVY = "#1C1917"
TEAL = "#171717"
SLATE_800 = "#1C1917"
SLATE_500 = "#57534E"
SLATE_200 = "#E7E3DC"
SLATE_50 = "#F7F5F2"
FONT = "'Plus Jakarta Sans', -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
DEFAULT_ORIGIN = "https://baseline.example.com"

TEXT_FOOTER = ("\n\n--\nBaseline, Server health checks\n"
               "This message was sent automatically. Please do not reply.")


def public_origin() -> str:
    origin = (os.getenv("PUBLIC_ORIGIN") or "").strip().rstrip("/")
    if not origin.startswith("https://"):
        domain = (os.getenv("DOMAIN_NAME") or "").strip()
        origin = f"https://{domain}" if domain and "example.com" not in domain else DEFAULT_ORIGIN
    return origin


def logo_url() -> str:
    return f"{public_origin()}/brand/email-logo-light.png"


def wrap_html(title: str, inner_html: str, preheader: str = "") -> str:
    """Return a full HTML document. ``inner_html`` must already be escaped."""
    origin = public_origin()
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title></head>
<body style="margin:0;padding:0;background:{SLATE_50};font-family:{FONT};color:{SLATE_800};">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{escape(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{SLATE_50};">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:600px;background:#FFFFFF;border:1px solid {SLATE_200};border-radius:12px;">
<tr><td style="padding:24px 32px;border-bottom:3px solid {TEAL};">
<a href="{escape(origin)}" style="text-decoration:none;"><img src="{escape(logo_url())}" width="211" height="38" alt="Baseline" style="display:block;border:0;outline:none;width:211px;height:auto;font-family:{FONT};font-size:18px;font-weight:700;color:{NAVY};"></a>
</td></tr>
<tr><td style="padding:28px 32px;font-family:{FONT};font-size:15px;line-height:1.6;color:{SLATE_800};">
{inner_html}
</td></tr>
<tr><td style="padding:18px 32px;background:{NAVY};border-radius:0 0 11px 11px;font-family:{FONT};font-size:12px;line-height:1.5;color:#E7E3DC;">
<strong style="color:#FFFFFF;">Baseline</strong>, Server health checks<br>
This message was sent automatically. Please do not reply.
</td></tr>
</table>
</td></tr></table>
</body></html>"""


def button(href: str, label: str) -> str:
    return (f'<a href="{escape(href)}" style="display:inline-block;background:{TEAL};color:#FFFFFF;'
            f'text-decoration:none;font-weight:600;padding:12px 22px;border-radius:8px;">{escape(label)}</a>')
