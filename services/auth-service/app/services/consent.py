"""Consent management (GDPR Art. 6 and 7).

Each purpose has a lawful basis and a default:

* ``consent`` purposes are off until the person opts in (marketing,
  product analytics);
* ``legitimate_interest`` purposes are on until the person objects
  (operational alert email, SMS and WhatsApp).

Every grant and withdrawal is a new row in ``user_consents`` (who, what,
which policy version, when, from where, recorded by whom), so the history
is provable. The current state is the newest row per purpose. Services
enforce it through ``state_for_users`` (alert recipients drop withdrawn
channels) and the result is part of the GDPR export.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Iterable, List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.consent import UserConsent

POLICY_VERSION = "2026-10"


@dataclass(frozen=True)
class Purpose:
    key: str
    title: str
    basis: str  # consent | legitimate_interest
    default: bool
    description: str


PURPOSES: Dict[str, Purpose] = {p.key: p for p in (
    Purpose("alert_email", "Alert emails", "legitimate_interest", True,
            "Emails about incidents on the systems you monitor."),
    Purpose("alert_sms", "Alert SMS", "legitimate_interest", True,
            "Text messages for critical incidents and on-call paging."),
    Purpose("alert_whatsapp", "Alert WhatsApp", "legitimate_interest", True,
            "WhatsApp messages for critical incidents."),
    Purpose("product_analytics", "Product analytics", "consent", False,
            "Anonymous usage statistics that help us improve Baseline."),
    Purpose("marketing_email", "Product news", "consent", False,
            "Occasional emails about new features and events."),
)}


def require_purpose(key: str) -> Purpose:
    if key not in PURPOSES:
        raise KeyError(key)
    return PURPOSES[key]


async def history(session: AsyncSession, user_id: UUID) -> List[UserConsent]:
    return list((await session.execute(
        select(UserConsent).where(UserConsent.user_id == user_id)
        .order_by(UserConsent.created_at.desc(), UserConsent.id))).scalars().all())


def _current(rows: Iterable[UserConsent]) -> Dict[str, UserConsent]:
    latest: Dict[str, UserConsent] = {}
    for r in sorted(rows, key=lambda r: r.created_at):
        latest[r.purpose] = r
    return latest


def state_from_rows(rows: Iterable[UserConsent]) -> Dict[str, bool]:
    latest = _current(rows)
    return {k: (latest[k].granted if k in latest else p.default) for k, p in PURPOSES.items()}


async def current_state(session: AsyncSession, user_id: UUID) -> List[dict]:
    rows = await history(session, user_id)
    latest = _current(rows)
    out = []
    for k, p in PURPOSES.items():
        r = latest.get(k)
        out.append({
            "purpose": k, "title": p.title, "basis": p.basis, "description": p.description,
            "granted": r.granted if r else p.default, "explicit": r is not None,
            "policy_version": r.policy_version if r else None,
            "updated_at": r.created_at.isoformat() if r else None,
        })
    return out


async def state_for_users(session: AsyncSession, user_ids: List[UUID]) -> Dict[str, Dict[str, bool]]:
    if not user_ids:
        return {}
    rows = (await session.execute(select(UserConsent).where(UserConsent.user_id.in_(user_ids)))).scalars().all()
    by_user: Dict[str, list] = {}
    for r in rows:
        by_user.setdefault(str(r.user_id), []).append(r)
    return {str(u): state_from_rows(by_user.get(str(u), [])) for u in user_ids}


async def record(session: AsyncSession, *, user, purpose: str, granted: bool,
                 policy_version: Optional[str] = None, source: str = "web",
                 recorded_by=None, ip: Optional[str] = None, user_agent: Optional[str] = None) -> UserConsent:
    require_purpose(purpose)
    row = UserConsent(user_id=user.id, client_id=user.client_id, purpose=purpose, granted=granted,
                      policy_version=policy_version or POLICY_VERSION, source=source,
                      recorded_by=recorded_by, ip_address=ip, user_agent=(user_agent or "")[:500] or None,
                      created_at=datetime.now().astimezone())
    session.add(row)
    await session.commit()
    return row


def serialise(r: UserConsent) -> dict:
    return {"purpose": r.purpose, "granted": r.granted, "policy_version": r.policy_version,
            "source": r.source, "recorded_by": str(r.recorded_by) if r.recorded_by else None,
            "ip_address": r.ip_address, "time": r.created_at.isoformat()}
