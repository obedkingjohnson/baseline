"""
Alert Service  -  Core Business Logic

Alert lifecycle management, escalation policy matching, state machine,
and timeline recording.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import List, Optional

import sqlalchemy as sa
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import Alert, AlertPolicy, AlertStatus, AlertTimeline, Severity, TimelineAction
from app.schemas.alert import AlertCreate, AlertPolicyCreate, AlertPolicyUpdate, EscalationResult, NotificationChannel
from app.services.notification_service import dispatch_alert
from app.services.recipient_service import resolve_recipients
from services.shared.utils.exceptions import ResourceNotFoundError, ValidationError

logger = logging.getLogger("alert-service.alerts")


# ── State Machine ────────────────────────────────────────────────────

_VALID_TRANSITIONS = {
    AlertStatus.OPEN: {AlertStatus.ACKNOWLEDGED, AlertStatus.ESCALATED, AlertStatus.RESOLVED},
    AlertStatus.ACKNOWLEDGED: {AlertStatus.ESCALATED, AlertStatus.RESOLVED},
    AlertStatus.ESCALATED: {AlertStatus.RESOLVED},
    AlertStatus.RESOLVED: {AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED},  # can be reopened, fully or partially
}


def transition_allowed(current_status: AlertStatus, new_status: AlertStatus) -> bool:
    """Return True if the status transition is valid per the state machine."""
    return new_status in _VALID_TRANSITIONS.get(current_status, set())


# ── Timeline Helpers ─────────────────────────────────────────────────

async def _add_timeline_entry(
        session: AsyncSession,
        alert_id,
        action: TimelineAction,
        user_id: Optional[...] = None,
        details: Optional[str] = None,
) -> AlertTimeline:
    """Append an immutable timeline entry to an alert."""
    entry = AlertTimeline(
        alert_id=alert_id,
        action=action,
        user_id=user_id,
        details=details,
    )
    session.add(entry)
    await session.flush()
    return entry


# ── CRUD Operations ──────────────────────────────────────────────────

async def create_alert(session: AsyncSession, data: AlertCreate) -> Alert:
    """Create a new alert and record the 'created' timeline entry."""
    alert = Alert(
        asset_id=data.asset_id,
        client_id=data.client_id,
        severity=data.severity,
        title=data.title,
        description=data.description,
        source_upload_id=data.source_upload_id,
        source_analysis_id=data.source_analysis_id,
        source_filename=data.source_filename,
        category_key=data.category_key,
        metric_key=data.metric_key,
        metric_value=data.metric_value,
        metric_unit=data.metric_unit,
        metric_score=data.metric_score,
        threshold_warning=data.threshold_warning,
        threshold_critical=data.threshold_critical,
        threshold_direction=data.threshold_direction,
        resource_key=data.resource_key,
        status=AlertStatus.OPEN,
        escalation_count=0,
    )
    session.add(alert)
    await session.flush()

    await _add_timeline_entry(
        session,
        alert.id,
        TimelineAction.CREATED,
        details=f"Alert created with severity {data.severity.value}",
    )
    await session.commit()
    logger.info("Alert created: %s (severity=%s)", alert.id, alert.severity.value)
    return alert


async def get_alert(session: AsyncSession, alert_id) -> Alert:
    """Fetch a single alert by ID, raising if not found."""
    result = await session.execute(
        select(Alert).where(Alert.id == alert_id).options(
            sa.orm.selectinload(Alert.timeline)
        )
    )
    alert = result.scalar_one_or_none()
    if not alert:
        raise ResourceNotFoundError(f"Alert {alert_id} not found")
    return alert


async def list_alerts(
        session: AsyncSession,
        *,
        severity: Optional[Severity] = None,
        status: Optional[AlertStatus] = None,
        client_id: Optional[...] = None,
        asset_id: Optional[...] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        offset: int = 0,
        limit: int = 20,
) -> tuple[List[Alert], int]:
    """Return paginated alerts matching filters + total count."""
    conditions = []
    # The API passes schema enums (str values); the column is bound to the
    # model enums, whose DB labels are the member names. Convert first, or
    # PostgreSQL rejects e.g. 'open' for alert_status_enum.
    from app.models.alert import AlertStatus as _MStatus, Severity as _MSeverity
    if severity:
        conditions.append(Alert.severity == _MSeverity(getattr(severity, "value", severity)))
    if status:
        conditions.append(Alert.status == _MStatus(getattr(status, "value", status)))
    if client_id:
        conditions.append(Alert.client_id == client_id)
    else:
        # Clients in their retention period only show when asked for by id.
        from services.shared.client_retention import inactive_clients_select

        conditions.append(Alert.client_id.not_in(inactive_clients_select()))
    if asset_id:
        conditions.append(Alert.asset_id == asset_id)
    if date_from:
        conditions.append(Alert.created_at >= date_from)
    if date_to:
        conditions.append(Alert.created_at <= date_to)

    where_clause = and_(*conditions) if conditions else True

    # total count
    count_result = await session.execute(
        select(sa.func.count(Alert.id)).where(where_clause)
    )
    total = count_result.scalar() or 0

    # paginated items
    result = await session.execute(
        select(Alert)
        .where(where_clause)
        .order_by(Alert.created_at.desc())
        .offset(offset)
        .limit(limit)
        .options(sa.orm.selectinload(Alert.timeline))
    )
    items = list(result.scalars().all())
    return items, total


async def delete_alerts_by_source_upload(session: AsyncSession, source_upload_id) -> int:
    """Delete every alert whose evidence is the supplied output file.

    The alert timeline is cascade-deleted with each alert. This is used when
    an upload is deleted or re-analysed, ensuring the alert table never keeps
    claims whose backing evidence no longer exists.
    """
    result = await session.execute(
        sa.delete(Alert).where(Alert.source_upload_id == source_upload_id)
    )
    await session.commit()
    return int(result.rowcount or 0)


async def delete_alerts_by_asset(session: AsyncSession, asset_id) -> int:
    """Delete every alert belonging to an asset that is being deleted.

    Asset, upload and alert data live in separate services, so there is no
    cross-service foreign-key cascade. The core-service deletion flow calls
    upload-service, which in turn calls this endpoint before removing the
    asset's diagnostic evidence.
    """
    result = await session.execute(
        sa.delete(Alert).where(Alert.asset_id == asset_id)
    )
    await session.commit()
    return int(result.rowcount or 0)


# ── Actions ──────────────────────────────────────────────────────────

async def acknowledge_alert(
        session: AsyncSession,
        alert_id,
        user_id: Optional[...] = None,
        note: Optional[str] = None,
) -> Alert:
    """Acknowledge an open alert."""
    alert = await get_alert(session, alert_id)

    if not transition_allowed(alert.status, AlertStatus.ACKNOWLEDGED):
        raise ValidationError(
            f"Cannot acknowledge alert in status '{alert.status.value}'"
        )

    alert.status = AlertStatus.ACKNOWLEDGED
    alert.acknowledged_by = user_id

    await _add_timeline_entry(
        session,
        alert.id,
        TimelineAction.ACKNOWLEDGED,
        user_id=user_id,
        details=note or "Alert acknowledged",
    )
    await session.commit()
    logger.info("Alert %s acknowledged by %s", alert.id, user_id)
    return alert


async def resolve_alert(
        session: AsyncSession,
        alert_id,
        user_id: Optional[...] = None,
        note: Optional[str] = None,
) -> Alert:
    """Resolve an alert (terminal state)."""
    alert = await get_alert(session, alert_id)

    if not transition_allowed(alert.status, AlertStatus.RESOLVED):
        raise ValidationError(
            f"Cannot resolve alert in status '{alert.status.value}'"
        )

    alert.status = AlertStatus.RESOLVED
    alert.resolved_at = datetime.now(timezone.utc)

    await _add_timeline_entry(
        session,
        alert.id,
        TimelineAction.RESOLVED,
        user_id=user_id,
        details=note or "Alert resolved",
    )
    await session.commit()
    logger.info("Alert %s resolved by %s", alert.id, user_id)
    return alert


async def reopen_alert(
        session: AsyncSession,
        alert_id,
        target_status: AlertStatus = AlertStatus.OPEN,
        user_id: Optional[...] = None,
        note: Optional[str] = None,
) -> Alert:
    """Reopen a previously resolved alert  -  the issue recurred, or it was
    resolved in error. target_status lets the caller restore directly to
    OPEN (default) or ACKNOWLEDGED, rather than always forcing a full
    re-acknowledge step."""
    alert = await get_alert(session, alert_id)

    if not transition_allowed(alert.status, target_status):
        raise ValidationError(
            f"Cannot reopen alert in status '{alert.status.value}'"
        )

    alert.status = target_status
    alert.resolved_at = None

    await _add_timeline_entry(
        session,
        alert.id,
        TimelineAction.ACKNOWLEDGED if target_status == AlertStatus.ACKNOWLEDGED else TimelineAction.CREATED,
        user_id=user_id,
        details=note or f"Alert restored to {target_status.value}",
    )
    await session.commit()
    logger.info("Alert %s reopened by %s", alert.id, user_id)
    return alert


# ── Escalation ───────────────────────────────────────────────────────

async def check_escalation_policies(
        session: AsyncSession,
        alert: Alert,
) -> List[AlertPolicy]:
    """Return active policies matching the alert's client + severity."""
    severity_order = {Severity.INFORMATIONAL: 1, Severity.WARNING: 2, Severity.CRITICAL: 3}
    alert_level = severity_order.get(alert.severity, 0)

    result = await session.execute(
        select(AlertPolicy).where(
            and_(
                AlertPolicy.client_id == alert.client_id,
                AlertPolicy.is_active.is_(True),
                )
        )
    )
    policies = result.scalars().all()

    matched = []
    for policy in policies:
        policy_level = severity_order.get(policy.severity_filter, 0)
        if alert_level >= policy_level:
            matched.append(policy)

    logger.info(
        "Escalation policies for alert %s: %d matched",
        alert.id,
        len(matched),
    )
    return matched


async def _client_whatsapp(session: AsyncSession, client_id) -> Optional[str]:
    from sqlalchemy import text as _text

    try:
        async with session.begin_nested():  # savepoint: a failure must not undo the escalation
            row = (await session.execute(_text("SELECT whatsapp_number FROM public.clients WHERE id = :c"),
                                         {"c": client_id})).first()
    except Exception:  # clients table is owned by core-service
        logger.warning("Could not read the client's WhatsApp number", exc_info=True)
        return None
    return row[0] if row else None


async def process_escalation(
        session: AsyncSession,
        alert_id,
        user_id: Optional[...] = None,
) -> EscalationResult:
    """
    Execute escalation: check policies, send notifications, update status.

    Steps:
      1. Load alert + matching policies.
      2. Resolve real, opted-in recipients for the alert's client (see
         recipient_service.py)  -  replaces the previous
         recipient_email=None stub.
      3. Wait per-policy escalation delay (if any).
      4. Dispatch EMAIL individually to every resolved recipient; dispatch
         WEBHOOK/WHATSAPP/IN_APP at the policy level (unchanged  -  no real
         per-user preference exists for those channels yet).
      5. Increment escalation_count and transition status → ESCALATED.
      6. Record timeline entries.
    """
    alert = await get_alert(session, alert_id)

    from services.shared.client_retention import client_is_active

    if not await client_is_active(session, str(alert.client_id)):
        raise ValidationError("This client is deactivated, so its alerts are paused.")

    if not transition_allowed(alert.status, AlertStatus.ESCALATED):
        raise ValidationError(
            f"Cannot escalate alert in status '{alert.status.value}'"
        )

    policies = await check_escalation_policies(session, alert)
    matched_count = len(policies)
    errors: List[str] = []
    channels_dispatched: List[NotificationChannel] = []
    notifications_sent = 0

    # Resolved once per escalation  -  who should be notified depends on
    # the alert's client and each user's own preferences, not on which
    # policy matched.
    recipients = await resolve_recipients(str(alert.client_id))

    # FR-A-003 / FR-A-005: a maintenance window or an already-notified
    # alert in the same group silences notifications (status still moves).
    from app.services import ops_service

    suppressed_by: Optional[str] = None
    window = await ops_service.active_window(session, alert.client_id, alert.asset_id)
    if window is not None:
        suppressed_by = f"maintenance window '{window.name}'"
    else:
        leader = await ops_service.group_leader(session, alert)
        if leader is not None:
            suppressed_by = f"grouped with alert {leader.id}"
    if suppressed_by:
        policies = []
        errors.append(f"Notifications suppressed: {suppressed_by}")

    # FR-A-002: page the on-call primary (and backup on re-escalation) on
    # the policy's direct channels.
    oncall = await ops_service.on_call_targets(session, alert.client_id, alert.escalation_count) if policies else []
    if oncall:
        wanted = {NotificationChannel(c) for p in policies for c in p.notify_channels}
        for person in oncall:
            for ch, key in ((NotificationChannel.EMAIL, "email"), (NotificationChannel.SMS, "phone"),
                            (NotificationChannel.WHATSAPP, "phone")):
                if ch not in wanted or not person.get(key):
                    continue
                res = await dispatch_alert(alert, channels=[ch], recipient_email=person.get("email"),
                                           recipient_phone=person.get("phone"))
                if ch not in channels_dispatched:
                    channels_dispatched.append(ch)
                if res.get(ch.value):
                    notifications_sent += 1
                else:
                    errors.append(f"{ch.value} delivery failed for on-call {person.get('name', '')}".strip())

    for policy in policies:
        # A user clicking Escalate is an explicit immediate action. The policy
        # delay belongs to automatic/scheduled escalation, not this synchronous
        # request path; sleeping here made the HTTP request appear to hang for
        # 15+ minutes. Automatic delayed escalation should be handled by a
        # background scheduler/worker.
        await session.refresh(alert)
        if alert.status == AlertStatus.RESOLVED:
            logger.info("Alert %s resolved during escalation delay; aborting", alert.id)
            return EscalationResult(
                alert_id=alert.id,
                previous_status=alert.status,
                new_status=AlertStatus.RESOLVED,
                policies_matched=len(policies),
                channels_dispatched=[],
                notifications_sent=0,
                errors=["Alert was resolved during escalation delay"],
            )

        channels = [NotificationChannel(ch) for ch in policy.notify_channels]

        # EMAIL fans out individually to every resolved, opted-in
        # recipient  -  this is the real per-user delivery.
        if NotificationChannel.EMAIL in channels and recipients:
            for recipient in recipients:
                if not recipient.email:
                    continue
                result = await dispatch_alert(
                    alert,
                    channels=[NotificationChannel.EMAIL],
                    recipient_email=recipient.email,
                )
                if NotificationChannel.EMAIL not in channels_dispatched:
                    channels_dispatched.append(NotificationChannel.EMAIL)
                if result.get("email"):
                    notifications_sent += 1
                else:
                    errors.append(f"email delivery failed for {recipient.email}")

        # WEBHOOK / WHATSAPP / IN_APP stay policy-level, dispatched once
        # per policy  -  unchanged from before, since neither has a real
        # per-user preference to fan out over yet.
        remaining_channels = [c for c in channels if c != NotificationChannel.EMAIL]
        if remaining_channels:
            dispatch_results = await dispatch_alert(
                alert,
                channels=remaining_channels,
                webhook_url=policy.webhook_url,
                # BRD 6.5.1: the client's WhatsApp number, synced from Zoho CRM.
                recipient_phone=await _client_whatsapp(session, alert.client_id),
            )
            for ch_name, ok in dispatch_results.items():
                nc = NotificationChannel(ch_name)
                if nc not in channels_dispatched:
                    channels_dispatched.append(nc)
                if ok:
                    notifications_sent += 1
                else:
                    errors.append(f"{ch_name} delivery failed")

    # Transition status
    previous_status = alert.status
    alert.status = AlertStatus.ESCALATED
    alert.escalation_count += 1

    await _add_timeline_entry(
        session,
        alert.id,
        TimelineAction.ESCALATED,
        user_id=user_id,
        details=f"Escalation #{alert.escalation_count} executed; "
                f"{notifications_sent} notifications sent"
                + (f" (suppressed: {suppressed_by})" if suppressed_by else ""),
    )
    await session.commit()

    logger.info(
        "Alert %s escalated (%s → %s); %s notifications sent",
        alert.id,
        previous_status.value,
        alert.status.value,
        notifications_sent,
    )

    return EscalationResult(
        alert_id=alert.id,
        previous_status=previous_status,
        new_status=alert.status,
        policies_matched=matched_count,
        channels_dispatched=channels_dispatched,
        notifications_sent=notifications_sent,
        errors=errors,
    )


# ── Policy CRUD ──────────────────────────────────────────────────────

async def create_policy(session: AsyncSession, data: AlertPolicyCreate) -> AlertPolicy:
    """Create a new alert policy."""
    policy = AlertPolicy(
        client_id=data.client_id,
        name=data.name,
        severity_filter=data.severity_filter,
        escalation_delay_minutes=data.escalation_delay_minutes,
        notify_channels=[ch.value for ch in data.notify_channels],
        webhook_url=data.webhook_url,
        is_active=data.is_active,
    )
    session.add(policy)
    await session.commit()
    logger.info("AlertPolicy created: %s for client %s", policy.id, policy.client_id)
    return policy


async def list_policies(
        session: AsyncSession,
        client_id: Optional[...] = None,
        offset: int = 0,
        limit: int = 20,
) -> tuple[List[AlertPolicy], int]:
    """Return paginated policies + total count."""
    where_clause = AlertPolicy.client_id == client_id if client_id else True

    count_result = await session.execute(
        select(sa.func.count(AlertPolicy.id)).where(where_clause)
    )
    total = count_result.scalar() or 0

    result = await session.execute(
        select(AlertPolicy)
        .where(where_clause)
        .order_by(AlertPolicy.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    items = list(result.scalars().all())
    return items, total


async def get_policy(session: AsyncSession, policy_id) -> AlertPolicy:
    """Fetch a single policy by ID."""
    result = await session.execute(select(AlertPolicy).where(AlertPolicy.id == policy_id))
    policy = result.scalar_one_or_none()
    if not policy:
        raise ResourceNotFoundError(f"AlertPolicy {policy_id} not found")
    return policy


async def update_policy(
        session: AsyncSession,
        policy_id,
        data: AlertPolicyUpdate,
) -> AlertPolicy:
    """Partially update an alert policy."""
    policy = await get_policy(session, policy_id)

    update_data = data.model_dump(exclude_unset=True)
    if "notify_channels" in update_data and update_data["notify_channels"] is not None:
        update_data["notify_channels"] = [ch.value for ch in update_data["notify_channels"]]

    for field, value in update_data.items():
        setattr(policy, field, value)

    await session.commit()
    logger.info("AlertPolicy %s updated", policy.id)
    return policy


_ACTIVE_ALERT_STATUSES = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED, AlertStatus.ESCALATED)


def _evidence_key(category: Optional[str], metric: Optional[str], resource: Optional[str]) -> str:
    return f"{category or ''}\x1f{metric or ''}\x1f{resource or ''}"


async def _mark_superseded(session: AsyncSession, alert: Alert, superseded_by, details: str) -> None:
    alert.status = AlertStatus.SUPERSEDED
    alert.superseded_by_upload_id = superseded_by
    await _add_timeline_entry(session, alert.id, TimelineAction.SUPERSEDED, details=details)


async def apply_latest_alerts(session: AsyncSession, data) -> dict:
    """Keep open alerts for the newest generated file and supersede the rest.

    Alerts are not deleted here. Deletion happens only when the uploaded file
    that produced them is deleted.
    """
    superseded = 0
    updated = 0
    created = 0
    asset_alerts = list((await session.execute(
        select(Alert).where(Alert.asset_id == data.asset_id)
    )).scalars().all())

    if not data.is_latest:
        for alert in asset_alerts:
            if alert.source_upload_id == data.upload_id and alert.status in _ACTIVE_ALERT_STATUSES:
                await _mark_superseded(
                    session, alert, data.upload_id,
                    "Superseded because a newer generated output file is the current run.",
                )
                superseded += 1
        await session.commit()
        return {"created": 0, "updated": 0, "superseded": superseded}

    retain = {
        _evidence_key(finding.category_key, finding.metric_key, finding.resource_key): finding
        for finding in data.findings
        if finding.severity in ("warning", "critical")
    }
    matched: set[str] = set()
    for alert in asset_alerts:
        active = alert.status in _ACTIVE_ALERT_STATUSES
        if not active:
            continue
        if alert.source_upload_id != data.upload_id:
            await _mark_superseded(
                session, alert, data.upload_id,
                "Superseded by a newer generated output file.",
            )
            superseded += 1
            continue
        key = _evidence_key(alert.category_key, alert.metric_key, alert.resource_key)
        finding = retain.get(key)
        if finding is None:
            await _mark_superseded(
                session, alert, data.upload_id,
                "Superseded because the latest evaluation of this file no longer reports the breach.",
            )
            superseded += 1
            continue
        matched.add(key)
        alert.severity = Severity(finding.severity)
        alert.title = finding.title
        alert.description = finding.description
        alert.source_analysis_id = data.analysis_id
        alert.source_filename = data.source_filename
        alert.metric_value = finding.metric_value
        alert.metric_unit = finding.metric_unit
        alert.metric_score = finding.metric_score
        alert.threshold_warning = finding.threshold_warning
        alert.threshold_critical = finding.threshold_critical
        alert.threshold_direction = finding.threshold_direction
        updated += 1

    for key, finding in retain.items():
        if key in matched:
            continue
        alert = Alert(
            asset_id=data.asset_id,
            client_id=data.client_id,
            severity=Severity(finding.severity),
            title=finding.title,
            description=finding.description,
            source_upload_id=data.upload_id,
            source_analysis_id=data.analysis_id,
            source_filename=data.source_filename,
            category_key=finding.category_key,
            metric_key=finding.metric_key,
            resource_key=finding.resource_key,
            metric_value=finding.metric_value,
            metric_unit=finding.metric_unit,
            metric_score=finding.metric_score,
            threshold_warning=finding.threshold_warning,
            threshold_critical=finding.threshold_critical,
            threshold_direction=finding.threshold_direction,
            status=AlertStatus.OPEN,
            escalation_count=0,
        )
        if data.client_id is None:
            continue
        session.add(alert)
        await session.flush()
        await _add_timeline_entry(
            session, alert.id, TimelineAction.CREATED,
            details=f"Alert created with severity {finding.severity}",
        )
        created += 1

    await session.commit()
    return {"created": created, "updated": updated, "superseded": superseded}


async def promote_latest_alerts(session: AsyncSession, asset_id, keep_upload_id) -> dict:
    """After the current file is deleted, restore the new latest file's alerts."""
    reopened = 0
    superseded = 0
    asset_alerts = list((await session.execute(
        select(Alert).where(Alert.asset_id == asset_id)
    )).scalars().all())

    if keep_upload_id is not None:
        for alert in asset_alerts:
            if (
                alert.source_upload_id == keep_upload_id
                and alert.status == AlertStatus.SUPERSEDED
                and alert.superseded_by_upload_id != keep_upload_id
            ):
                alert.status = AlertStatus.OPEN
                alert.superseded_by_upload_id = None
                await _add_timeline_entry(
                    session, alert.id, TimelineAction.CREATED,
                    details="Restored because this file is again the latest generated output.",
                )
                reopened += 1

    for alert in asset_alerts:
        if alert.status not in _ACTIVE_ALERT_STATUSES:
            continue
        if keep_upload_id is not None and alert.source_upload_id == keep_upload_id:
            continue
        await _mark_superseded(
            session, alert, keep_upload_id,
            "Superseded because it does not belong to the latest generated output file.",
        )
        superseded += 1

    await session.commit()
    return {"reopened": reopened, "superseded": superseded}


async def delete_policy(session: AsyncSession, policy_id) -> None:
    """Delete an alert policy."""
    policy = await get_policy(session, policy_id)
    await session.delete(policy)
    await session.commit()
    logger.info("AlertPolicy %s deleted", policy_id)


_OPEN_STATES = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED, AlertStatus.ESCALATED)
_STALE_METRIC = "collection.check_in"


async def set_collection_stale(session: AsyncSession, *, asset_id, client_id, hostname: str, open_alert: bool) -> dict:
    """Open or resolve the single check-in alert for an asset."""
    rows = (await session.execute(
        select(Alert).where(
            Alert.asset_id == asset_id,
            Alert.metric_key == _STALE_METRIC,
            Alert.status.in_(_OPEN_STATES),
        )
    )).scalars().all()
    if open_alert:
        if rows:
            return {"created": 0, "resolved": 0, "id": str(rows[0].id)}
        name = (hostname or "This asset")[:200]
        alert = await create_alert(session, AlertCreate(
            asset_id=asset_id,
            client_id=client_id,
            severity="warning",
            title="Check-in is overdue",
            description=f"{name} has not checked in within the stale window.",
            metric_key=_STALE_METRIC,
            category_key="collection",
        ))
        return {"created": 1, "resolved": 0, "id": str(alert.id)}
    resolved = 0
    for alert in rows:
        await resolve_alert(session, alert.id, note="Check-in resumed.")
        resolved += 1
    return {"created": 0, "resolved": resolved}