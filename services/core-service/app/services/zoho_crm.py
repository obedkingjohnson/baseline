"""Zoho CRM sync (BRD 6.5.1): pull each client's WhatsApp number from the
CRM so alert delivery always uses current contact details.

Configuration (all optional; sync is disabled until set):

* ``ZOHO_CRM_API_URL`` (default ``https://www.zohoapis.com/crm/v7``)
* ``ZOHO_ACCOUNTS_URL`` (default ``https://accounts.zoho.com``)
* either ``ZOHO_ACCESS_TOKEN``, or ``ZOHO_CLIENT_ID`` + ``ZOHO_CLIENT_SECRET``
  + ``ZOHO_REFRESH_TOKEN`` (preferred: a fresh token is minted per run)
* ``ZOHO_CRM_MODULE`` (default ``Accounts``) and ``ZOHO_CRM_WHATSAPP_FIELD``
  (default ``WhatsApp_Number``)
* ``ZOHO_CRM_SYNC_INTERVAL_MINUTES``: run automatically (0 = manual only)

Matching: a client linked by ``zoho_account_id`` first, otherwise an exact
case-insensitive name match, which then records the link. The CRM only
ever updates ``whatsapp_number`` (and ``contact_phone`` when it is empty).
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.client import Client

logger = logging.getLogger("core-service.zoho-crm")

_NON_DIGIT = re.compile(r"[^\d+]")
E164 = re.compile(r"^\+[1-9]\d{6,14}$")


class ZohoNotConfigured(RuntimeError):
    pass


def normalise_phone(raw: Optional[str], default_cc: str = "") -> Optional[str]:
    """Best-effort E.164: keep digits, turn 00 into +, add the default
    country code to national numbers. Returns None if still invalid."""
    if not raw:
        return None
    n = _NON_DIGIT.sub("", str(raw))
    if n.startswith("00"):
        n = "+" + n[2:]
    elif not n.startswith("+") and default_cc:
        n = default_cc + n.lstrip("0")
    elif not n.startswith("+"):
        n = "+" + n
    return n if E164.match(n) else None


def configured() -> bool:
    return bool(settings.zoho_access_token or (
        settings.zoho_client_id and settings.zoho_client_secret and settings.zoho_refresh_token))


async def _token(client: httpx.AsyncClient) -> str:
    from services.shared.zoho_oauth import access_token

    if not configured():
        raise ZohoNotConfigured("Zoho CRM credentials are not configured")
    return await access_token(client, accounts_url=settings.zoho_accounts_url,
                              client_id=settings.zoho_client_id, client_secret=settings.zoho_client_secret,
                              refresh_token=settings.zoho_refresh_token, static_token=settings.zoho_access_token)


async def fetch_accounts(client: httpx.AsyncClient, token: str) -> List[Dict[str, Any]]:
    field = settings.zoho_crm_whatsapp_field
    out: List[Dict[str, Any]] = []
    page = 1
    while page <= 50:  # 10,000 records; plenty for a client list
        r = await client.get(f"{settings.zoho_crm_api_url}/{settings.zoho_crm_module}", params={
            "fields": f"Account_Name,Phone,{field}", "page": page, "per_page": 200},
            headers={"Authorization": f"Zoho-oauthtoken {token}"})
        if r.status_code == 204:
            break
        if r.status_code != 200:
            raise RuntimeError(f"Zoho CRM returned HTTP {r.status_code}")
        body = r.json()
        out.extend(body.get("data") or [])
        if not (body.get("info") or {}).get("more_records"):
            break
        page += 1
    return out


async def sync(session: AsyncSession) -> Dict[str, Any]:
    """Run one sync. Caller provides a session with platform/system scope."""
    if not configured():
        raise ZohoNotConfigured("Zoho CRM credentials are not configured")
    field = settings.zoho_crm_whatsapp_field
    stats = {"fetched": 0, "matched": 0, "updated": 0, "unmatched": [], "invalid_numbers": 0}
    async with httpx.AsyncClient(timeout=20) as http:
        records = await fetch_accounts(http, await _token(http))
    stats["fetched"] = len(records)
    now = datetime.now(timezone.utc)
    for rec in records:
        zid, name = str(rec.get("id") or ""), (rec.get("Account_Name") or "").strip()
        client = None
        if zid:
            client = (await session.execute(select(Client).where(Client.zoho_account_id == zid))).scalar_one_or_none()
        if client is None and name:
            client = (await session.execute(select(Client).where(
                func.lower(Client.name) == name.lower(), Client.zoho_account_id.is_(None)))).scalars().first()
        if client is None:
            if name:
                stats["unmatched"].append(name)
            continue
        stats["matched"] += 1
        number = normalise_phone(rec.get(field) or rec.get("Phone"), settings.zoho_default_country_code)
        if (rec.get(field) or rec.get("Phone")) and number is None:
            stats["invalid_numbers"] += 1
        changed = False
        if zid and client.zoho_account_id != zid:
            client.zoho_account_id, changed = zid, True
        if number and client.whatsapp_number != number:
            client.whatsapp_number, changed = number, True
        if number and not client.contact_phone:
            client.contact_phone = number
        client.crm_synced_at = now
        stats["updated"] += int(changed)
        await session.flush()  # later name matches must see this link
    await session.commit()
    stats["unmatched"] = stats["unmatched"][:50]
    logger.info("Zoho CRM sync: %s fetched, %s matched, %s updated", stats["fetched"], stats["matched"], stats["updated"])
    return stats


LAST_RUN_KEY = "crm_sync:last"


async def record_run(session: AsyncSession, ok: bool, stats: Dict[str, Any] | None = None,
                     error: str | None = None, trigger: str = "manual") -> Dict[str, Any]:
    """Remember the outcome of the latest sync for the status screen."""
    import json

    from sqlalchemy import text

    run = {"time": datetime.now(timezone.utc).isoformat(), "ok": ok, "trigger": trigger,
           "error": error, "stats": {k: v for k, v in (stats or {}).items()}}
    try:
        await session.rollback()
        await session.execute(text("INSERT INTO system_settings (key, value) VALUES (:k, :v) "
                                   "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"),
                              {"k": LAST_RUN_KEY, "v": json.dumps(run)})
        await session.commit()
    except Exception:
        logger.warning("Could not record the CRM sync result", exc_info=True)
    return run


async def last_run(session: AsyncSession) -> Dict[str, Any] | None:
    import json

    from sqlalchemy import text

    row = (await session.execute(text("SELECT value FROM system_settings WHERE key = :k"),
                                 {"k": LAST_RUN_KEY})).scalar_one_or_none()
    return json.loads(row) if row else None


async def sync_loop(interval_minutes: int) -> None:
    import asyncio

    from app.database import async_session_factory
    from services.shared import rls

    rls.set_system_request()
    while True:
        try:
            async with async_session_factory() as session:
                try:
                    stats = await sync(session)
                    await record_run(session, True, stats, trigger="scheduled")
                except (RuntimeError, ValueError, httpx.HTTPError) as exc:
                    await record_run(session, False, error=str(exc)[:300], trigger="scheduled")
                    raise
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Scheduled Zoho CRM sync failed")
        await asyncio.sleep(interval_minutes * 60)
