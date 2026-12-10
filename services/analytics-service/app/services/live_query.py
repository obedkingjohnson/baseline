"""Read live samples at the resolution that fits the requested range."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from services.shared.live_schema import LIVE_1H_DAYS, LIVE_5M_DAYS, LIVE_RAW_DAYS, choose_resolution
from services.shared import platform_settings as ps

LIVE_RETENTION_KEY = "live_retention"


def retention_defaults() -> dict:
    def number(name: str, default: int) -> int:
        raw = os.getenv(name, "").strip()
        if not raw:
            return default
        try:
            return max(0, int(raw))
        except ValueError:
            return default

    return {
        "raw_days": number("LIVE_RAW_RETENTION_DAYS", LIVE_RAW_DAYS),
        "rollup_5m_days": number("LIVE_ROLLUP_5M_RETENTION_DAYS", LIVE_5M_DAYS),
        "rollup_1h_days": number("LIVE_ROLLUP_1H_RETENTION_DAYS", LIVE_1H_DAYS),
    }


def parse_range(start: datetime | None, end: datetime | None, preset: str | None) -> tuple[datetime, datetime]:
    now = datetime.now(timezone.utc)
    presets = {
        "15m": timedelta(minutes=15),
        "1h": timedelta(hours=1),
        "6h": timedelta(hours=6),
        "24h": timedelta(hours=24),
        "7d": timedelta(days=7),
        "30d": timedelta(days=30),
    }
    if preset in presets:
        return now - presets[preset], now
    if start is None or end is None:
        return now - timedelta(hours=1), now
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    if end <= start:
        raise ValueError("The end of the range has to be after the start.")
    if end - start > timedelta(days=400):
        raise ValueError("Choose a range of 400 days or less.")
    return start, end


async def retention_rules(session: AsyncSession) -> dict:
    return await ps.load(session, LIVE_RETENTION_KEY, retention_defaults(), fresh=True)


async def sync_live_retention(meta_session, metrics_session) -> dict | None:
    rules = await retention_rules(meta_session)
    exists = (await metrics_session.execute(text(
        "SELECT to_regprocedure('public.baseline_set_live_retention(integer, integer, integer)')"))).scalar()
    if not exists:
        return None
    await metrics_session.execute(text(
        "SELECT public.baseline_set_live_retention(:raw, :five, :hour)"
    ), {"raw": int(rules["raw_days"]), "five": int(rules["rollup_5m_days"]), "hour": int(rules["rollup_1h_days"])})
    await metrics_session.commit()
    return rules


async def asset_for_user(session: AsyncSession, asset_id: str, *, client_id: str | None, unrestricted: bool) -> dict | None:
    row = (await session.execute(text(
        "SELECT id::text AS id, hostname, tenant_id::text AS client_id FROM assets WHERE id = CAST(:id AS uuid)"
    ), {"id": asset_id})).mappings().first()
    if row is None:
        return None
    if not unrestricted and row["client_id"] != client_id:
        return None
    return dict(row)


async def series(metrics: AsyncSession, meta: AsyncSession, *, asset_id: str, metrics_names: list[str],
                 start: datetime, end: datetime, requested: str | None) -> dict:
    rules = await retention_rules(meta)
    resolution = choose_resolution(
        start, end, raw_days=int(rules["raw_days"]), rollup_5m_days=int(rules["rollup_5m_days"]), requested=requested,
    )
    if resolution == "raw":
        rows = (await metrics.execute(text("""
            SELECT metric, series_key, time AS bucket, value AS avg_value, value AS min_value, value AS max_value
            FROM live_samples_v
            WHERE asset_id = CAST(:asset AS uuid) AND metric IN :names
              AND time >= :start AND time <= :end
            ORDER BY time ASC
        """).bindparams(bindparam("names", expanding=True)),
            {"asset": asset_id, "names": metrics_names, "start": start, "end": end})).mappings().all()
    else:
        view = "live_samples_5m_v" if resolution == "5m" else "live_samples_1h_v"
        rows = (await metrics.execute(text(f"""
            SELECT metric, series_key, bucket, avg_value, min_value, max_value
            FROM {view}
            WHERE asset_id = CAST(:asset AS uuid) AND metric IN :names
              AND bucket >= :start AND bucket <= :end
            ORDER BY bucket ASC
        """).bindparams(bindparam("names", expanding=True)),
            {"asset": asset_id, "names": metrics_names, "start": start, "end": end})).mappings().all()
    grouped: dict[str, dict[str, list]] = {}
    for row in rows:
        grouped.setdefault(row["metric"], {}).setdefault(row["series_key"] or "", []).append({
            "time": row["bucket"].isoformat() if hasattr(row["bucket"], "isoformat") else str(row["bucket"]),
            "value": row["avg_value"],
            "min": row["min_value"],
            "max": row["max_value"],
        })
    return {"resolution": resolution, "series": grouped, "from": start.isoformat(), "to": end.isoformat()}


async def processes(metrics: AsyncSession, asset_id: str, start: datetime, end: datetime) -> list[dict]:
    rows = (await metrics.execute(text("""
        SELECT DISTINCT ON (pid, name) time, pid, name, cpu_pct, mem_pct, rss_bytes
        FROM live_processes_v
        WHERE asset_id = CAST(:asset AS uuid) AND time >= :start AND time <= :end
        ORDER BY pid, name, time DESC
    """), {"asset": asset_id, "start": start, "end": end})).mappings().all()
    ranked = sorted(rows, key=lambda row: float(row["cpu_pct"] or 0), reverse=True)[:8]
    return [{
        "time": row["time"].isoformat(),
        "pid": row["pid"],
        "name": row["name"],
        "cpu_pct": row["cpu_pct"],
        "mem_pct": row["mem_pct"],
        "rss_bytes": row["rss_bytes"],
    } for row in ranked]


async def fleet(meta: AsyncSession, metrics: AsyncSession, *, client_id: str | None) -> list[dict]:
    where = ""
    params: dict = {}
    if client_id:
        where = " WHERE a.tenant_id = CAST(:cid AS uuid)"
        params["cid"] = client_id
    assets = [dict(row) for row in (await meta.execute(text(f"""
        SELECT a.id::text AS id, a.hostname, a.tenant_id::text AS client_id, c.name AS client_name,
               ag.last_check_in, ag.agent_version, ag.status AS agent_status,
               COALESCE(s.live_enabled, false) AS client_live,
               COALESCE(s.live_interval_seconds, 15) AS live_interval,
               COALESCE(s.stale_after_seconds, 7200) AS stale_after,
               COALESCE(o.live_mode, 'inherit') AS live_mode,
               COALESCE(o.mode, 'inherit') AS asset_mode,
               COALESCE(s.default_mode, 'off') AS client_mode
        FROM assets a
        LEFT JOIN clients c ON c.id = a.tenant_id
        LEFT JOIN asset_agents ag ON ag.asset_id = a.id AND ag.revoked_at IS NULL
        LEFT JOIN collection_client_settings s ON s.client_id = a.tenant_id
        LEFT JOIN asset_collection_settings o ON o.asset_id = a.id
        {where}
        ORDER BY c.name, a.hostname
    """), params)).mappings().all()]
    latest: dict[tuple[str, str], float] = {}
    if assets:
        rows = (await metrics.execute(text("""
            SELECT DISTINCT ON (asset_id, metric) asset_id::text AS asset_id, metric, value
            FROM live_samples_v
            WHERE series_key = '' AND metric IN :names
            ORDER BY asset_id, metric, time DESC
        """).bindparams(bindparam("names", expanding=True)),
            {"names": ["cpu.used_pct", "mem.used_pct", "swap.used_pct", "disk.used_pct"]})).mappings().all()
        latest = {(row["asset_id"], row["metric"]): row["value"] for row in rows}
    from services.shared.collection import agent_online, effective_live, effective_mode

    now = datetime.now(timezone.utc)
    out = []
    for asset in assets:
        live = effective_live(asset["client_live"], asset["live_mode"]) and effective_mode(asset["client_mode"], asset["asset_mode"]) == "always_on"
        seen = asset["last_check_in"]
        out.append({
            "id": asset["id"],
            "hostname": asset["hostname"],
            "client_id": asset["client_id"],
            "client_name": asset["client_name"],
            "live_enabled": live,
            "last_check_in": seen.isoformat() if seen else None,
            "online": agent_online(seen, live=live, interval_seconds=int(asset["live_interval"] or 15),
                                   stale_after_seconds=int(asset["stale_after"] or 7200), now=now) if seen else False,
            "version": asset["agent_version"],
            "cpu_pct": latest.get((asset["id"], "cpu.used_pct")),
            "mem_pct": latest.get((asset["id"], "mem.used_pct")),
            "swap_pct": latest.get((asset["id"], "swap.used_pct")),
            "disk_pct": latest.get((asset["id"], "disk.used_pct")),
        })
    return out
