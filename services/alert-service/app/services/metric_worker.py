"""Evaluate metric alert rules and open or resolve the existing alert rows.

Escalation stays with the on-call worker. This pass only decides whether a
rule is firing, records one open alert per rule and asset and series, and
sends the rule's channels unless a silence or maintenance window is active.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.alert import AlertCreate, NotificationChannel, Severity
from app.services import ops_service
from app.services.alert_service import acknowledge_alert, create_alert, resolve_alert
from app.services.metric_eval import decide, is_silenced
from app.services.notification_service import dispatch_alert

logger = logging.getLogger("alert-service.metric-worker")


def _in_scope(rule: dict, asset: dict) -> bool:
    if rule["scope"] == "asset":
        return str(rule["asset_id"]) == asset["id"]
    if rule["scope"] == "client":
        return str(rule["client_id"]) == asset["client_id"]
    return rule["scope"] == "all"


async def _rows(session: AsyncSession, sql: str, params: dict | None = None) -> list[dict]:
    return [dict(row) for row in (await session.execute(text(sql), params or {})).mappings().all()]


async def _samples_from_metrics(rules: list[dict], assets: list[dict], now: datetime) -> dict:
    """Latest window of live samples, keyed by rule and asset. Empty when the table is absent."""
    if not rules or not assets:
        return {}
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    from app.config import get_settings

    engine = create_async_engine(get_settings().metrics_database_url)
    grouped: dict[tuple[str, str], dict[str, list]] = {}
    try:
        async with AsyncSession(engine) as metrics:
            exists = (await metrics.execute(text("SELECT to_regclass('public.live_samples_v')"))).scalar()
            if not exists:
                return {}
            horizon = max(int(rule["duration_seconds"] or 0) for rule in rules) + 120
            rows = (await metrics.execute(text("""
                SELECT asset_id::text AS asset_id, metric, series_key, time, value
                FROM live_samples_v WHERE time >= :start
            """), {"start": now - timedelta(seconds=horizon)})).mappings().all()
    except Exception:
        logger.exception("live sample read failed")
        return {}
    finally:
        await engine.dispose()
    by_metric: dict[tuple[str, str], dict[str, list]] = {}
    for row in rows:
        bucket = by_metric.setdefault((row["asset_id"], row["metric"]), {})
        bucket.setdefault(row["series_key"] or "", []).append((row["time"], float(row["value"])))
    for rule in rules:
        for asset in assets:
            if not _in_scope(rule, asset):
                continue
            found = by_metric.get((asset["id"], rule["metric"])) or {rule["series_key"] or "": []}
            grouped[(rule["id"], asset["id"])] = {key: sorted(points) for key, points in found.items()}
    return grouped


async def run_pass(now: datetime | None = None, *, samples: dict | None = None,
                   seen: dict | None = None, notify: bool = True) -> list[dict]:
    """One evaluation. ``samples`` and ``seen`` override the databases for tests."""
    from services.shared import rls

    moment = now or datetime.now(timezone.utc)
    actions: list[dict] = []
    # A fresh engine keeps this pass on the caller's event loop. The shared
    # pool belongs to the service loop and cannot be borrowed from a test.
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.config import get_settings

    engine = create_async_engine(get_settings().database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        with rls.system_context():
            async with factory() as session:
                actions.extend(await _evaluate(session, moment, samples, seen, notify))
    finally:
        await engine.dispose()
    return actions


async def _evaluate(session, moment, samples, seen, notify: bool) -> list[dict]:
    actions: list[dict] = []
    rules = await _rows(session, """
        SELECT id::text AS id, name, scope, client_id::text AS client_id, asset_id::text AS asset_id,
               kind, metric, series_key, operator, threshold, duration_seconds, severity, channels,
               teams_webhook_url, slack_webhook_url, webhook_url
        FROM metric_alert_rules WHERE enabled = true
          AND (client_id IS NULL OR client_id NOT IN (SELECT id FROM clients WHERE is_active IS FALSE))
    """)
    states = {
        (row["rule_id"], row["asset_id"], row["series_key"]): row
        for row in await _rows(session, """
            SELECT id::text AS id, rule_id::text AS rule_id, asset_id::text AS asset_id,
                   series_key, alert_id::text AS alert_id
            FROM metric_alert_states WHERE state = 'firing'
        """)
    }
    assets = await _rows(session, """
        SELECT id::text AS id, tenant_id::text AS client_id, hostname FROM assets
        WHERE tenant_id NOT IN (SELECT id FROM clients WHERE is_active IS FALSE)
    """)
    if seen is None:
        seen = {
            row["asset_id"]: row["last_check_in"]
            for row in await _rows(session, """
                SELECT asset_id::text AS asset_id, last_check_in FROM asset_agents WHERE revoked_at IS NULL
            """)
        }
    silences = await _rows(session, """
        SELECT rule_id::text AS rule_id, client_id::text AS client_id, asset_id::text AS asset_id,
               starts_at, ends_at FROM metric_silences
    """)
    if samples is None:
        samples = await _samples_from_metrics(rules, assets, moment)
    for rule in rules:
        targets = [asset for asset in assets if _in_scope(rule, asset)]
        duration = int(rule["duration_seconds"] or 0)
        for asset in targets:
            grouped = (samples or {}).get((rule["id"], asset["id"]), {rule["series_key"] or "": []})
            if rule["kind"] == "offline":
                grouped = {"": []}
            for series_key, points in grouped.items():
                if rule["series_key"] not in ("", "*") and series_key != rule["series_key"]:
                    continue
                if rule["kind"] != "offline" and rule["series_key"] == "" and series_key != "":
                    continue
                firing = states.get((rule["id"], asset["id"], series_key or ""))
                window = await ops_service.active_window(session, uuid.UUID(asset["client_id"]), uuid.UUID(asset["id"]), moment)
                quiet = window is not None or is_silenced(rule["id"], asset["id"], asset["client_id"], silences, moment)
                action, value = decide(
                    rule["kind"], points=points or [], operator=rule["operator"] or "gt",
                    threshold=rule["threshold"], duration=duration, now=moment,
                    last_seen=(seen or {}).get(asset["id"]), firing=firing is not None,
                )
                if action == "noop":
                    continue
                if action == "fire":
                    alert_id = await _open(session, rule, asset, series_key or "", value, moment, notify and not quiet)
                else:
                    alert_id = firing["alert_id"] if firing else None
                    await _close(session, firing, moment)
                actions.append({
                    "action": action, "rule_id": rule["id"], "asset_id": asset["id"],
                    "alert_id": alert_id, "quiet": quiet,
                })
    return actions


async def _open(session, rule, asset, series_key, value, now, notify: bool) -> str:
    severity = Severity(rule["severity"]) if rule["severity"] in Severity._value2member_map_ else Severity.WARNING
    title = f"{asset['hostname']}: {rule['name']}"
    description = _description(rule, value)
    alert = await create_alert(session, AlertCreate(
        asset_id=uuid.UUID(asset["id"]), client_id=uuid.UUID(asset["client_id"]), severity=severity,
        title=title[:255], description=description, category_key="live", metric_key=rule["metric"][:140],
        metric_value=value, resource_key=(series_key or None),
    ))
    await session.execute(text("""
        INSERT INTO metric_alert_states (
            id, rule_id, asset_id, client_id, series_key, state, alert_id, last_value, fired_at, hostname, created_at, updated_at
        ) VALUES (
            :id, CAST(:rule AS uuid), CAST(:asset AS uuid), CAST(:client AS uuid), :series, 'firing',
            CAST(:alert AS uuid), :value, :now, :host, :now, :now
        )
    """), {
        "id": uuid.uuid4(), "rule": rule["id"], "asset": asset["id"], "client": asset["client_id"],
        "series": series_key, "alert": str(alert.id), "value": value, "now": now, "host": asset["hostname"],
    })
    await session.commit()
    if notify:
        await _notify(session, rule, alert, asset["client_id"])
    return str(alert.id)


async def _close(session, firing, now) -> None:
    if firing and firing.get("alert_id"):
        try:
            await resolve_alert(session, uuid.UUID(firing["alert_id"]), note="The metric recovered.")
        except Exception:
            logger.exception("could not resolve alert %s", firing.get("alert_id"))
    if firing:
        await session.execute(text("""
            UPDATE metric_alert_states SET state = 'resolved', resolved_at = :now, updated_at = :now WHERE id = CAST(:id AS uuid)
        """), {"now": now, "id": firing["id"]})
        await session.commit()


def _description(rule: dict, value) -> str:
    if rule["kind"] == "offline":
        return f"No data from the agent for {int(rule['duration_seconds'] / 60)} minutes."
    if rule["kind"] == "rate":
        shown = "n/a" if value is None else f"{value:.2f} per minute"
        return f"{rule['metric']} changed at {shown} ({rule['operator']} {rule['threshold']})."
    shown = "n/a" if value is None else f"{value:.2f}"
    minutes = max(int(rule["duration_seconds"] / 60), 0)
    return f"{rule['metric']} is {shown}, {rule['operator']} {rule['threshold']} for {minutes} minutes."


async def _notify(session, rule, alert, client_id: str) -> None:
    people = await ops_service.on_call_targets(session, uuid.UUID(client_id), 0)
    email = next((person.get("email") for person in people if person.get("email")), None)
    phone = next((person.get("phone") for person in people if person.get("phone")), None)
    channels = []
    for name in rule["channels"] or []:
        try:
            channels.append(NotificationChannel(name))
        except ValueError:
            continue
    if not channels:
        return
    await dispatch_alert(
        alert, channels, webhook_url=rule.get("webhook_url"), recipient_email=email, recipient_phone=phone,
        teams_webhook_url=rule.get("teams_webhook_url"), slack_webhook_url=rule.get("slack_webhook_url"),
    )


async def acknowledge_state(session: AsyncSession, state_id: str, user_id: str | None) -> dict | None:
    row = (await session.execute(text("""
        SELECT id::text AS id, alert_id::text AS alert_id, client_id::text AS client_id, state
        FROM metric_alert_states WHERE id = CAST(:id AS uuid)
    """), {"id": state_id})).mappings().first()
    if row is None:
        return None
    now = datetime.now(timezone.utc)
    await session.execute(text("""
        UPDATE metric_alert_states SET acked_at = :now, acked_by = CAST(:user AS uuid), updated_at = :now
        WHERE id = CAST(:id AS uuid)
    """), {"now": now, "id": state_id, "user": user_id})
    await session.commit()
    if row["alert_id"] and row["state"] == "firing":
        try:
            await acknowledge_alert(session, uuid.UUID(row["alert_id"]), uuid.UUID(user_id) if user_id else None,
                                    note="Acknowledged from metric alert history.")
        except Exception:
            logger.info("metric state %s acknowledged without an open alert transition", state_id)
    return {"id": state_id, "acked_at": now.isoformat()}


async def metric_eval_loop(interval_seconds: int = 30) -> None:
    from services.shared import rls

    rls.set_system_request()
    while True:
        try:
            await run_pass()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("metric evaluation failed")
        await asyncio.sleep(interval_seconds)


def default_interval() -> int:
    import os
    raw = os.getenv("METRIC_EVAL_SECONDS", "").strip()
    if not raw:
        return 30
    try:
        return max(10, int(raw))
    except ValueError:
        return 30
