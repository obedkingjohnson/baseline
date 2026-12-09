"""Settings for automatic collection, enrolment tokens, and stale check-ins.

The Upload page is not involved. A client or asset opts in here, and the
upload service accepts automated reports only when the effective mode matches.
"""

from __future__ import annotations

import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from services.shared.collection import (
    AGENT_SECONDS,
    ASSET_MODES,
    AUTOMATED_MODES,
    CLIENT_MODES,
    DEFAULT_AGENT,
    DEFAULT_GRADE,
    DEFAULT_LIVE_INTERVAL,
    DEFAULT_SCHEDULE,
    DEFAULT_STALE,
    LIVE_MODES,
    MODE_LABELS,
    REFRESH_VALUES,
    SCHEDULE_SECONDS,
    STALE_SECONDS,
    TOKEN_PREFIX,
    agent_online,
    clamp_live_interval,
    effective_live,
    effective_mode,
    hash_secret,
    mode_is_automated,
)
from services.shared.internal_auth import internal_headers

logger = logging.getLogger("baseline.collection")

_ALLOWED = {
    "schedule_seconds": SCHEDULE_SECONDS,
    "agent_seconds": AGENT_SECONDS,
    "stale_after_seconds": STALE_SECONDS,
}


def _uuid(value: str | None) -> uuid.UUID | None:
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def _iso(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def commands_for(origin: str, token: str | None, mode: str) -> dict:
    """Install lines. The token is included only when the caller just generated it."""
    base = origin.rstrip("/")
    uninstall = {
        "linux": f'curl -fsSL "{base}/api/v1/collect/uninstall/linux" | sudo bash',
        "windows": (
            "powershell -NoProfile -Command "
            f"\"Invoke-WebRequest -Uri '{base}/api/v1/collect/uninstall/windows' -OutFile $env:TEMP\\baseline-uninstall.ps1; "
            "powershell -NoProfile -ExecutionPolicy Bypass -File $env:TEMP\\baseline-uninstall.ps1\""
        ),
    }
    install = None
    if token:
        install = {
            "linux": (
                f'curl -fsSL -H "X-Enrolment-Token: {token}" '
                f'"{base}/api/v1/collect/install/linux?mode={mode}" | sudo bash'
            ),
            "windows": (
                "powershell -NoProfile -Command "
                f"\"Invoke-WebRequest -Headers @{{'X-Enrolment-Token'='{token}'}} "
                f"-Uri '{base}/api/v1/collect/install/windows?mode={mode}' -OutFile $env:TEMP\\baseline-install.ps1; "
                "powershell -NoProfile -ExecutionPolicy Bypass -File $env:TEMP\\baseline-install.ps1\""
            ),
        }
    if token and install is not None:
        install["aix"] = (
            f'curl -fsSL -H "X-Enrolment-Token: {token}" '
            f'"{base}/api/v1/collect/install/aix?mode={mode}" | ksh'
        )
        install["vios"] = (
            f'curl -fsSL -H "X-Enrolment-Token: {token}" '
            f'"{base}/api/v1/collect/install/vios?mode={mode}" | oem_setup_env ksh'
        )
    uninstall["aix"] = f'curl -fsSL "{base}/api/v1/collect/uninstall/aix" | ksh'
    uninstall["vios"] = f'curl -fsSL "{base}/api/v1/collect/uninstall/vios" | oem_setup_env ksh'
    return {"install": install, "uninstall": uninstall, "label": MODE_LABELS.get(mode, mode)}


async def _clients(session: AsyncSession, client_id: str | None) -> list[dict]:
    sql = "SELECT id::text AS id, name FROM clients"
    params: dict = {}
    if client_id:
        sql += " WHERE id = CAST(:cid AS uuid)"
        params["cid"] = client_id
    sql += " ORDER BY name"
    rows = (await session.execute(text(sql), params)).mappings().all()
    return [dict(row) for row in rows]


async def _maps(session: AsyncSession, client_id: str | None):
    where = ""
    params: dict = {}
    if client_id:
        where = " WHERE client_id = CAST(:cid AS uuid)"
        params["cid"] = client_id
    settings = {
        row["client_id"]: dict(row)
        for row in (await session.execute(text(
            "SELECT client_id::text AS client_id, default_mode, schedule_seconds, agent_seconds, "
            "stale_after_seconds, grade_every_seconds, live_enabled, live_interval_seconds "
            "FROM collection_client_settings" + where
        ), params)).mappings().all()
    }
    asset_where = ""
    asset_params: dict = {}
    if client_id:
        asset_where = " WHERE tenant_id = CAST(:cid AS uuid)"
        asset_params["cid"] = client_id
    assets = [dict(row) for row in (await session.execute(text(
        "SELECT id::text AS id, hostname, tenant_id::text AS client_id FROM assets"
        + asset_where + " ORDER BY hostname"
    ), asset_params)).mappings().all()]
    override_rows = [dict(row) for row in (await session.execute(text(
        "SELECT asset_id::text AS asset_id, mode, live_mode FROM asset_collection_settings" + where
    ), params)).mappings().all()]
    overrides = {row["asset_id"]: row["mode"] for row in override_rows}
    live_overrides = {row["asset_id"]: row["live_mode"] for row in override_rows}
    agents = {
        row["asset_id"]: dict(row)
        for row in (await session.execute(text(
            "SELECT asset_id::text AS asset_id, mode, agent_version, status, last_check_in "
            "FROM asset_agents WHERE revoked_at IS NULL" + (
                " AND client_id = CAST(:cid AS uuid)" if client_id else ""
            )
        ), params)).mappings().all()
    }
    tokens = {
        row["client_id"]: dict(row)
        for row in (await session.execute(text(
            "SELECT client_id::text AS client_id, id::text AS id, prefix, created_at "
            "FROM enrolment_tokens WHERE revoked_at IS NULL" + (
                " AND client_id = CAST(:cid AS uuid)" if client_id else ""
            )
        ), params)).mappings().all()
    }
    return settings, assets, overrides, live_overrides, agents, tokens


def _asset_row(asset: dict, client_mode: str, overrides: dict, live_overrides: dict, agents: dict, *,
               live_enabled: bool, live_interval: int, stale_after: int, now: datetime) -> dict:
    chosen = overrides.get(asset["id"], "inherit")
    effective = effective_mode(client_mode, chosen)
    live_mode = live_overrides.get(asset["id"], "inherit")
    live = effective_live(live_enabled, live_mode) and effective == "always_on"
    agent = agents.get(asset["id"])
    status = None
    if agent:
        status = "paused" if agent["mode"] != effective else agent["status"]
    seen = agent["last_check_in"] if agent else None
    return {
        "id": asset["id"],
        "hostname": asset["hostname"],
        "mode": chosen,
        "effective_mode": effective,
        "effective_label": MODE_LABELS.get(effective, effective),
        "live_mode": live_mode,
        "live_enabled": live,
        "last_check_in": _iso(seen) if agent else None,
        "online": agent_online(seen, live=live, interval_seconds=live_interval, stale_after_seconds=stale_after, now=now) if agent else False,
        "version": agent["agent_version"] if agent else None,
        "status": status,
        "enrolled": agent is not None,
    }


async def collection_view(session: AsyncSession, *, client_id: str | None, user_id: str, origin: str,
                          fresh_token: str | None = None, fresh_client: str | None = None) -> dict:
    clients = await _clients(session, client_id)
    settings, assets, overrides, live_overrides, agents, tokens = await _maps(session, client_id)
    by_client: dict[str, list] = {row["id"]: [] for row in clients}
    automated = False
    now = datetime.now(timezone.utc)
    for asset in assets:
        cfg = settings.get(asset["client_id"], {})
        client_mode = cfg.get("default_mode", "off")
        item = _asset_row(
            asset, client_mode, overrides, live_overrides, agents,
            live_enabled=bool(cfg.get("live_enabled")),
            live_interval=clamp_live_interval(cfg.get("live_interval_seconds") or DEFAULT_LIVE_INTERVAL),
            stale_after=int(cfg.get("stale_after_seconds") or DEFAULT_STALE),
            now=now,
        )
        if mode_is_automated(item["effective_mode"]):
            automated = True
        by_client.setdefault(asset["client_id"], []).append(item)

    pref = (await session.execute(text(
        "SELECT auto_refresh FROM collection_preferences WHERE user_id = CAST(:u AS uuid)"
    ), {"u": user_id})).scalar_one_or_none() if _uuid(user_id) else None
    refresh_value = pref if pref in REFRESH_VALUES else "off"

    out_clients = []
    for client in clients:
        cfg = settings.get(client["id"], {})
        mode = cfg.get("default_mode", "off")
        asset_rows = by_client.get(client["id"], [])
        enabled = [name for name in AUTOMATED_MODES if mode == name or any(
            row["effective_mode"] == name for row in asset_rows
        )]
        token = tokens.get(client["id"])
        revealed = fresh_token if fresh_client == client["id"] else None
        blocks = {}
        for name in enabled:
            blocks[name] = commands_for(origin, revealed, name)
        out_clients.append({
            "id": client["id"],
            "name": client["name"],
            "mode": mode,
            "schedule_seconds": int(cfg.get("schedule_seconds") or DEFAULT_SCHEDULE),
            "agent_seconds": int(cfg.get("agent_seconds") or DEFAULT_AGENT),
            "stale_after_seconds": int(cfg.get("stale_after_seconds") or DEFAULT_STALE),
            "grade_every_seconds": int(cfg.get("grade_every_seconds") or DEFAULT_GRADE),
            "live_enabled": bool(cfg.get("live_enabled")),
            "live_interval_seconds": clamp_live_interval(cfg.get("live_interval_seconds") or DEFAULT_LIVE_INTERVAL),
            "token": None if token is None else {
                "id": token["id"], "prefix": token["prefix"], "created_at": _iso(token["created_at"]),
            },
            "commands": blocks,
            "assets": asset_rows,
        })
    return {
        "clients": out_clients,
        "automation_enabled": automated,
        "refresh": {"value": refresh_value, "available": automated, "seconds": _refresh_seconds(refresh_value, automated)},
    }


def _refresh_seconds(value: str, available: bool) -> int:
    if not available or value == "off":
        return 0
    return int(value)


async def save_client(session: AsyncSession, client_id: str, body: dict) -> None:
    mode = body.get("mode")
    if mode not in CLIENT_MODES:
        raise ValueError("Choose Off, Scheduled collector, or Always-on agent.")
    current = (await session.execute(text(
        "SELECT schedule_seconds, agent_seconds, stale_after_seconds, grade_every_seconds, "
        "live_enabled, live_interval_seconds "
        "FROM collection_client_settings WHERE client_id = CAST(:cid AS uuid)"
    ), {"cid": client_id})).mappings().first()
    values = {
        "schedule_seconds": int((current or {}).get("schedule_seconds") or DEFAULT_SCHEDULE),
        "agent_seconds": int((current or {}).get("agent_seconds") or DEFAULT_AGENT),
        "stale_after_seconds": int((current or {}).get("stale_after_seconds") or DEFAULT_STALE),
        "grade_every_seconds": int((current or {}).get("grade_every_seconds") or DEFAULT_GRADE),
        "live_enabled": bool((current or {}).get("live_enabled")),
        "live_interval_seconds": clamp_live_interval((current or {}).get("live_interval_seconds") or DEFAULT_LIVE_INTERVAL),
    }
    for key, allowed in _ALLOWED.items():
        if body.get(key) is None:
            continue
        number = int(body[key])
        if number not in allowed:
            raise ValueError("That interval is not one of the supported choices.")
        values[key] = number
    if "live_enabled" in body and body.get("live_enabled") is not None:
        values["live_enabled"] = bool(body.get("live_enabled"))
    if body.get("live_interval_seconds") is not None:
        values["live_interval_seconds"] = clamp_live_interval(body.get("live_interval_seconds"))
    await session.execute(text("""
        INSERT INTO collection_client_settings
            (client_id, default_mode, schedule_seconds, agent_seconds, stale_after_seconds,
             grade_every_seconds, live_enabled, live_interval_seconds, updated_at)
        VALUES (CAST(:cid AS uuid), :mode, :schedule_seconds, :agent_seconds, :stale_after_seconds,
                :grade_every_seconds, :live_enabled, :live_interval_seconds, now())
        ON CONFLICT (client_id) DO UPDATE SET
            default_mode = EXCLUDED.default_mode,
            schedule_seconds = EXCLUDED.schedule_seconds,
            agent_seconds = EXCLUDED.agent_seconds,
            stale_after_seconds = EXCLUDED.stale_after_seconds,
            grade_every_seconds = EXCLUDED.grade_every_seconds,
            live_enabled = EXCLUDED.live_enabled,
            live_interval_seconds = EXCLUDED.live_interval_seconds,
            updated_at = now()
    """), {"cid": client_id, "mode": mode, **values})
    await session.commit()


async def save_asset_mode(session: AsyncSession, asset_id: str, mode: str | None, live_mode: str | None = None) -> dict:
    if mode is not None and mode not in ASSET_MODES:
        raise ValueError("Choose Inherit from client, Off, Scheduled collector, or Always-on agent.")
    if live_mode is not None and live_mode not in LIVE_MODES:
        raise ValueError("Choose Inherit, On, or Off for live monitoring.")
    if mode is None and live_mode is None:
        raise ValueError("Choose a collection mode or a live monitoring override.")
    asset = (await session.execute(text(
        "SELECT id::text AS id, tenant_id::text AS client_id, hostname FROM assets WHERE id = CAST(:id AS uuid)"
    ), {"id": asset_id})).mappings().first()
    if asset is None:
        raise LookupError("Asset not found.")
    current = (await session.execute(text(
        "SELECT mode, live_mode FROM asset_collection_settings WHERE asset_id = CAST(:id AS uuid)"
    ), {"id": asset_id})).mappings().first()
    chosen = mode or (current["mode"] if current else "inherit")
    live = live_mode or (current["live_mode"] if current else "inherit")
    await session.execute(text("""
        INSERT INTO asset_collection_settings (asset_id, client_id, mode, live_mode, updated_at)
        VALUES (CAST(:id AS uuid), CAST(:cid AS uuid), :mode, :live, now())
        ON CONFLICT (asset_id) DO UPDATE SET mode = EXCLUDED.mode, live_mode = EXCLUDED.live_mode, updated_at = now()
    """), {"id": asset_id, "cid": asset["client_id"], "mode": chosen, "live": live})
    await session.commit()
    return {
        "id": asset["id"], "client_id": asset["client_id"], "hostname": asset["hostname"],
        "mode": chosen, "live_mode": live,
    }


async def issue_token(session: AsyncSession, client_id: str, user_id: str | None) -> str:
    exists = (await session.execute(text(
        "SELECT 1 FROM clients WHERE id = CAST(:cid AS uuid)"
    ), {"cid": client_id})).first()
    if exists is None:
        raise LookupError("Client not found.")
    now = datetime.now(timezone.utc)
    await session.execute(text(
        "UPDATE enrolment_tokens SET revoked_at = :now WHERE client_id = CAST(:cid AS uuid) AND revoked_at IS NULL"
    ), {"now": now, "cid": client_id})
    raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
    uid = _uuid(user_id)
    await session.execute(text("""
        INSERT INTO enrolment_tokens (id, client_id, prefix, token_hash, created_by, created_at)
        VALUES (:id, CAST(:cid AS uuid), :prefix, :token_hash, :uid, :now)
    """), {
        "id": uuid.uuid4(), "cid": client_id, "prefix": raw[:12], "token_hash": hash_secret(raw),
        "uid": uid, "now": now,
    })
    await session.commit()
    logger.info("enrolment token created for client %s prefix %s", client_id, raw[:12])
    return raw


async def revoke_token(session: AsyncSession, client_id: str) -> None:
    await session.execute(text(
        "UPDATE enrolment_tokens SET revoked_at = now() WHERE client_id = CAST(:cid AS uuid) AND revoked_at IS NULL"
    ), {"cid": client_id})
    await session.commit()
    logger.info("enrolment token revoked for client %s", client_id)


async def save_refresh(session: AsyncSession, user_id: str, client_id: str | None, value: str) -> None:
    if value not in REFRESH_VALUES:
        raise ValueError("Choose Off, 30s, 1m, or 5m.")
    uid = _uuid(user_id)
    if uid is None:
        raise ValueError("The account id is not valid.")
    await session.execute(text("""
        INSERT INTO collection_preferences (user_id, client_id, auto_refresh)
        VALUES (:uid, CAST(:cid AS uuid), :value)
        ON CONFLICT (user_id) DO UPDATE SET auto_refresh = EXCLUDED.auto_refresh, client_id = EXCLUDED.client_id
    """), {"uid": uid, "cid": client_id, "value": value})
    await session.commit()


async def asset_collection(session: AsyncSession, asset_id: str) -> dict | None:
    asset = (await session.execute(text(
        "SELECT id::text AS id, hostname, tenant_id::text AS client_id FROM assets WHERE id = CAST(:id AS uuid)"
    ), {"id": asset_id})).mappings().first()
    if asset is None:
        return None
    cfg = (await session.execute(text(
        "SELECT default_mode, live_enabled, live_interval_seconds, stale_after_seconds "
        "FROM collection_client_settings WHERE client_id = CAST(:cid AS uuid)"
    ), {"cid": asset["client_id"]})).mappings().first()
    override = (await session.execute(text(
        "SELECT mode, live_mode FROM asset_collection_settings WHERE asset_id = CAST(:id AS uuid)"
    ), {"id": asset_id})).mappings().first()
    agent = (await session.execute(text(
        "SELECT mode, agent_version, status, last_check_in FROM asset_agents "
        "WHERE asset_id = CAST(:id AS uuid) AND revoked_at IS NULL"
    ), {"id": asset_id})).mappings().first()
    chosen = override["mode"] if override else "inherit"
    live_mode = override["live_mode"] if override else "inherit"
    client_mode = cfg["default_mode"] if cfg else "off"
    effective = effective_mode(client_mode, chosen)
    live_on = effective_live(bool(cfg["live_enabled"]) if cfg else False, live_mode) and effective == "always_on"
    interval = clamp_live_interval(cfg["live_interval_seconds"] if cfg else DEFAULT_LIVE_INTERVAL)
    stale_after = int(cfg["stale_after_seconds"] if cfg else DEFAULT_STALE)
    seen = agent["last_check_in"] if agent else None
    samples = [dict(row) for row in (await session.execute(text(
        "SELECT metric_name, value, unit, time FROM collection_samples "
        "WHERE asset_id = CAST(:id AS uuid) AND time > now() - interval '1 day' "
        "ORDER BY time ASC LIMIT 240"
    ), {"id": asset_id})).mappings().all()]
    return {
        "asset_id": asset["id"],
        "client_id": asset["client_id"],
        "hostname": asset["hostname"],
        "mode": chosen,
        "effective_mode": effective,
        "effective_label": MODE_LABELS.get(effective, effective),
        "automated": mode_is_automated(effective),
        "live_mode": live_mode,
        "live_enabled": live_on,
        "live_interval_seconds": interval,
        "online": agent_online(seen, live=live_on, interval_seconds=interval, stale_after_seconds=stale_after, now=datetime.now(timezone.utc)) if agent else False,
        "last_check_in": _iso(seen) if agent else None,
        "version": agent["agent_version"] if agent else None,
        "status": agent["status"] if agent else None,
        "samples": [
            {"metric": row["metric_name"], "value": row["value"], "unit": row["unit"], "time": _iso(row["time"])}
            for row in samples
        ],
    }


async def refresh_state(session: AsyncSession, user_id: str, client_id: str | None) -> dict:
    view = await collection_view(session, client_id=client_id, user_id=user_id, origin="https://baseline.local")
    return view["refresh"]


async def sweep_stale(session: AsyncSession, settings) -> int:
    """Open one alert when an automated asset stops checking in, and close it on recovery."""
    rows = (await session.execute(text("""
        SELECT a.asset_id::text AS asset_id, a.client_id::text AS client_id, a.hostname,
               a.last_check_in, a.created_at, a.mode AS enrolled_mode, a.stale_alert_open,
               COALESCE(s.default_mode, 'off') AS client_mode,
               COALESCE(s.stale_after_seconds, 7200) AS stale_after,
               COALESCE(o.mode, 'inherit') AS asset_mode
        FROM asset_agents a
        LEFT JOIN collection_client_settings s ON s.client_id = a.client_id
        LEFT JOIN asset_collection_settings o ON o.asset_id = a.asset_id
        WHERE a.revoked_at IS NULL
    """))).mappings().all()
    now = datetime.now(timezone.utc)
    opened = 0
    url = settings.alert_service_url.rstrip("/") + "/api/v1/alerts/collection-stale"
    headers = internal_headers(settings)
    async with httpx.AsyncClient(timeout=10.0) as client:
        for row in rows:
            effective = effective_mode(row["client_mode"], row["asset_mode"])
            reference = row["last_check_in"] or row["created_at"]
            if reference is not None and reference.tzinfo is None:
                reference = reference.replace(tzinfo=timezone.utc)
            late = reference is not None and (now - reference) > timedelta(seconds=int(row["stale_after"]))
            should_open = mode_is_automated(effective) and late
            if should_open and not row["stale_alert_open"]:
                ok = await _stale_call(client, url, headers, row, open_alert=True)
                if ok:
                    opened += 1
                    await _mark_stale(session, row["asset_id"], open_alert=True)
            elif row["stale_alert_open"] and not should_open:
                ok = await _stale_call(client, url, headers, row, open_alert=False)
                if ok:
                    await _mark_stale(session, row["asset_id"], open_alert=False)
    await session.commit()
    return opened


async def _stale_call(client, url: str, headers: dict, row, *, open_alert: bool) -> bool:
    try:
        response = await client.post(url, headers=headers, json={
            "asset_id": row["asset_id"],
            "client_id": row["client_id"],
            "hostname": row["hostname"],
            "open": open_alert,
        })
    except Exception as exc:
        logger.warning("stale alert call failed for asset %s: %s", row["asset_id"], type(exc).__name__)
        return False
    if response.status_code >= 300:
        logger.warning("stale alert call rejected for asset %s: %s", row["asset_id"], response.status_code)
        return False
    return True


async def _mark_stale(session: AsyncSession, asset_id: str, *, open_alert: bool) -> None:
    await session.execute(text(
        "UPDATE asset_agents SET stale_alert_open = :open, status = :status WHERE asset_id = CAST(:id AS uuid)"
    ), {"open": open_alert, "status": "stale" if open_alert else "online", "id": asset_id})
