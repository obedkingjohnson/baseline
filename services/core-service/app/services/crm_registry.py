"""Optional CRM providers.

Zoho CRM is the provider that ships with Baseline. Add another by giving it
an id, a configured() check and a sync coroutine, then list it from providers().
"""
from __future__ import annotations

from typing import Any


def providers() -> list[dict[str, Any]]:
    from app.services import zoho_crm

    return [{
        "id": "zoho",
        "name": "Zoho CRM",
        "configured": bool(zoho_crm.configured()),
        "purpose": "Pull client contact numbers into Baseline",
    }]
