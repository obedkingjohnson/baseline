"""Periodic automatic alert escalation worker."""
import asyncio
import logging
from datetime import datetime, timezone, timedelta
from sqlalchemy import select
from app.database import session_factory
from app.models.alert import Alert, AlertStatus
from app.services import ops_service
from app.services.alert_service import check_escalation_policies, process_escalation

logger = logging.getLogger("alert-service.escalation-worker")

async def run_escalation_pass() -> None:
    async with session_factory() as session:
        # Clients in their retention period (deactivated) are paused.
        from services.shared.client_retention import inactive_clients_select

        paused = inactive_clients_select()
        alerts = (await session.execute(select(Alert).where(
            Alert.status == AlertStatus.OPEN, Alert.client_id.not_in(paused)))).scalars().all()
        now = datetime.now(timezone.utc)
        for alert in alerts:
            try:
                if await ops_service.active_window(session, alert.client_id, alert.asset_id, now):
                    continue  # FR-A-003: nothing auto-escalates during maintenance
                policies = await check_escalation_policies(session, alert)
                if not policies:
                    continue
                due_at = min(alert.created_at + timedelta(minutes=p.escalation_delay_minutes) for p in policies)
                if due_at <= now:
                    await process_escalation(session, alert.id, user_id=None)
            except Exception:
                await session.rollback()
                logger.exception("Automatic escalation failed for alert %s", alert.id)

async def escalation_loop(interval_seconds: int = 60) -> None:
    from services.shared import rls

    # Background task: runs in its own context as trusted system code.
    rls.set_system_request()
    while True:
        try:
            await run_escalation_pass()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Escalation pass failed")
        await asyncio.sleep(interval_seconds)
