"""SMS and WhatsApp delivery behind a small provider abstraction (FR-A-001).

``SMS_PROVIDER`` picks the adapter:

* ``none`` (default): nothing is sent; the attempt is logged and reported
  as not delivered, so a missing configuration never fails silently.
* ``twilio``: Twilio Programmable Messaging. Needs ``TWILIO_ACCOUNT_SID``,
  ``TWILIO_AUTH_TOKEN`` and ``TWILIO_FROM_NUMBER`` (E.164). WhatsApp uses
  ``TWILIO_WHATSAPP_FROM`` when set (for example ``whatsapp:+14155238886``).

Adding a provider means implementing ``SmsProvider.send`` and registering
it in ``_PROVIDERS``.
"""

from __future__ import annotations

import logging
import re
from typing import Protocol

import httpx

from app.config import get_settings

logger = logging.getLogger("alert-service.sms")

E164 = re.compile(r"^\+[1-9]\d{6,14}$")
MAX_BODY = 1500  # Twilio rejects bodies over 1600 characters


class SmsProvider(Protocol):
    name: str

    async def send(self, to: str, body: str, *, whatsapp: bool = False) -> bool: ...


def _mask(number: str) -> str:
    return number[:4] + "***" + number[-2:] if len(number) > 6 else "***"


class NullProvider:
    name = "none"

    async def send(self, to: str, body: str, *, whatsapp: bool = False) -> bool:
        logger.warning("SMS provider not configured; not sending %s to %s",
                       "WhatsApp" if whatsapp else "SMS", _mask(to))
        return False


class TwilioProvider:
    name = "twilio"
    api = "https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"

    def __init__(self, account_sid: str, auth_token: str, from_number: str,
                 whatsapp_from: str = "", timeout: float = 10.0):
        self.sid, self.token, self.from_number = account_sid, auth_token, from_number
        self.whatsapp_from, self.timeout = whatsapp_from, timeout

    async def send(self, to: str, body: str, *, whatsapp: bool = False) -> bool:
        if not E164.match(to):
            logger.warning("Refusing to send to a number not in E.164 format: %s", _mask(to))
            return False
        if whatsapp and not self.whatsapp_from:
            logger.warning("TWILIO_WHATSAPP_FROM not set; WhatsApp to %s skipped", _mask(to))
            return False
        data = {
            "To": f"whatsapp:{to}" if whatsapp else to,
            "From": self.whatsapp_from if whatsapp else self.from_number,
            "Body": body[:MAX_BODY],
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.post(self.api.format(sid=self.sid), data=data, auth=(self.sid, self.token))
        except httpx.HTTPError as exc:
            logger.error("Twilio request failed for %s: %s", _mask(to), exc)
            return False
        if r.status_code in (200, 201):
            return True
        logger.error("Twilio rejected message to %s: HTTP %s", _mask(to), r.status_code)
        return False


def get_provider() -> SmsProvider:
    s = get_settings()
    if s.sms_provider == "twilio":
        if not (s.twilio_account_sid and s.twilio_auth_token and s.twilio_from_number):
            logger.warning("SMS_PROVIDER=twilio but TWILIO_* settings are incomplete; SMS disabled")
            return NullProvider()
        return TwilioProvider(s.twilio_account_sid, s.twilio_auth_token, s.twilio_from_number,
                              s.twilio_whatsapp_from, s.webhook_timeout_seconds)
    return NullProvider()


async def send_sms(to: str, body: str) -> bool:
    return await get_provider().send(to, body)
