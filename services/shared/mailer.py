"""Outbound e-mail over SMTP for scheduled report delivery.

Configured entirely from the environment; nothing is sent unless
``SMTP_HOST`` and ``SMTP_FROM`` are set:

* ``SMTP_HOST``, ``SMTP_PORT`` (default 587)
* ``SMTP_USERNAME``, ``SMTP_PASSWORD`` (optional, for authenticated relays)
* ``SMTP_FROM`` sender address
* ``SMTP_STARTTLS`` (default true) or ``SMTP_SSL`` (implicit TLS, port 465)
"""

from __future__ import annotations

import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from typing import Iterable, Sequence

_EMAIL = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")


class MailError(RuntimeError):
    pass


def _flag(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def mail_configured() -> bool:
    return bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM"))


def zoho_mail_configured() -> bool:
    """True when the same Zoho Mail settings alert e-mail uses are present."""
    from services.shared.zoho_oauth import refresh_configured

    has_token = bool(os.getenv("ZOHO_ACCESS_TOKEN")) or refresh_configured(
        os.getenv("ZOHO_CLIENT_ID", ""), os.getenv("ZOHO_CLIENT_SECRET", ""), os.getenv("ZOHO_REFRESH_TOKEN", ""),
    )
    return bool(os.getenv("ZOHO_MAIL_ACCOUNT_ID") and os.getenv("ZOHO_MAIL_FROM_ADDRESS") and has_token)


def any_mail_configured() -> bool:
    return mail_configured() or zoho_mail_configured()


def valid_address(addr: str) -> bool:
    return bool(addr) and "\r" not in addr and "\n" not in addr and bool(_EMAIL.match(addr))


def send_mail(to: Sequence[str], subject: str, body: str,
              attachments: Iterable[tuple[str, bytes, str]] = (),
              html: str | None = None) -> None:
    """Send one message to ``to``. ``body`` is the plain-text part; ``html``
    (optional) is added as the HTML alternative. Raises ``MailError`` on any
    failure."""
    if not mail_configured():
        raise MailError("SMTP is not configured")
    recipients = [a.strip() for a in to if a and a.strip()]
    bad = [a for a in recipients if not valid_address(a)]
    if bad or not recipients:
        raise MailError("invalid recipient address")
    if "\r" in subject or "\n" in subject:
        raise MailError("invalid subject")

    msg = EmailMessage()
    msg["From"] = os.environ["SMTP_FROM"]
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = subject
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")
    for filename, data, mimetype in attachments:
        maintype, _, subtype = mimetype.partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream", filename=filename)

    host = os.environ["SMTP_HOST"]
    use_ssl = _flag("SMTP_SSL", False)
    port = int(os.getenv("SMTP_PORT", "465" if use_ssl else "587"))
    ctx = ssl.create_default_context()
    try:
        if use_ssl:
            server = smtplib.SMTP_SSL(host, port, context=ctx, timeout=30)
        else:
            server = smtplib.SMTP(host, port, timeout=30)
        with server:
            if not use_ssl and _flag("SMTP_STARTTLS", True):
                server.starttls(context=ctx)
            user = os.getenv("SMTP_USERNAME")
            if user:
                server.login(user, os.getenv("SMTP_PASSWORD", ""))
            server.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        raise MailError(f"SMTP delivery failed: {type(exc).__name__}") from exc


async def send_with_attachment(
    to: Sequence[str],
    subject: str,
    body: str,
    attachments: Iterable[tuple[str, bytes, str]] = (),
    html: str | None = None,
) -> str:
    """Send via Zoho Mail when that is configured, otherwise SMTP.

    Reports need a PDF attachment. Alerts already prefer Zoho Mail and fall
    back to the same SMTP settings. Returns ``zoho`` or ``smtp``.
    """
    if zoho_mail_configured():
        await _send_zoho(list(to), subject, body, list(attachments), html)
        return "zoho"
    if mail_configured():
        import asyncio
        await asyncio.to_thread(send_mail, to, subject, body, attachments, html)
        return "smtp"
    raise MailError("Mail is not configured. Set Zoho Mail or SMTP_HOST and SMTP_FROM.")


async def _send_zoho(to: list[str], subject: str, body: str,
                     attachments: list[tuple[str, bytes, str]], html: str | None) -> None:
    import base64

    import httpx

    from services.shared.zoho_oauth import ZohoAuthError, access_token

    recipients = [a.strip() for a in to if a and a.strip()]
    bad = [a for a in recipients if not valid_address(a)]
    if bad or not recipients:
        raise MailError("invalid recipient address")
    account = os.environ["ZOHO_MAIL_ACCOUNT_ID"]
    api = os.getenv("ZOHO_MAIL_API_URL", "https://mail.zoho.com/api").rstrip("/")
    payload: dict = {
        "fromAddress": os.environ["ZOHO_MAIL_FROM_ADDRESS"],
        "toAddress": ", ".join(recipients),
        "subject": subject,
        "content": html or body,
        "mailFormat": "html" if html else "plaintext",
        "askReceipt": "no",
    }
    if attachments:
        payload["attachments"] = [
            {
                "attachmentName": name,
                "attachmentContent": base64.b64encode(data).decode("ascii"),
            }
            for name, data, _mime in attachments
        ]
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            token = await access_token(
                client,
                accounts_url=os.getenv("ZOHO_ACCOUNTS_URL", "https://accounts.zoho.com"),
                client_id=os.getenv("ZOHO_CLIENT_ID", ""),
                client_secret=os.getenv("ZOHO_CLIENT_SECRET", ""),
                refresh_token=os.getenv("ZOHO_REFRESH_TOKEN", ""),
                static_token=os.getenv("ZOHO_ACCESS_TOKEN", ""),
            )
            response = await client.post(
                f"{api}/accounts/{account}/messages",
                json=payload,
                headers={"Authorization": f"Zoho-oauthtoken {token}", "Content-Type": "application/json"},
            )
    except ZohoAuthError as exc:
        raise MailError(f"Zoho Mail authentication failed: {exc}") from exc
    except Exception as exc:
        raise MailError(f"Zoho Mail delivery failed: {type(exc).__name__}") from exc
    if response.status_code not in (200, 201):
        raise MailError(f"Zoho Mail delivery failed: HTTP {response.status_code}")
