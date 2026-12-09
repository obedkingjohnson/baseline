"""
Alert Service  -  Multi-Channel Notification Delivery

Handles email (Zoho Mail API), WhatsApp (Zoho CRM → Meta API), and
webhook delivery (httpx) with template rendering via Jinja2.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Dict, List, Optional

import httpx
from jinja2 import BaseLoader, Environment

from app.config import get_settings
from app.models.alert import Alert
from app.schemas.alert import NotificationChannel
from services.shared import email_brand

logger = logging.getLogger("alert-service.notifications")
settings = get_settings()

# ── Jinja2 Templates ─────────────────────────────────────────────────

# Inner part only; services.shared.email_brand adds the branded header and footer.
_ALERT_EMAIL_HTML = """\
<p style="margin:0 0 12px;"><span style="display:inline-block;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:700;letter-spacing:.4px;color:#FFFFFF;background:{% if severity == 'critical' %}#DC2626{% elif severity == 'warning' %}#D97706{% else %}#171717{% endif %};">{{ severity.upper() }} ALERT</span></p>
<h1 style="margin:0 0 8px;font-size:20px;line-height:1.3;font-weight:700;color:#1C1917;">{{ title }}</h1>
<p style="margin:0 0 20px;color:#57534E;">{{ description or "No description provided." }}</p>
<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="width:100%;font-size:14px;color:#1C1917;border-top:1px solid #E7E3DC;">
  <tr><td style="padding:8px 12px 8px 0;font-weight:600;color:#57534E;width:110px;">Status</td><td style="padding:8px 0;">{{ status }}</td></tr>
  <tr><td style="padding:8px 12px 8px 0;font-weight:600;color:#57534E;">Asset</td><td style="padding:8px 0;">{{ asset_id }}</td></tr>
  <tr><td style="padding:8px 12px 8px 0;font-weight:600;color:#57534E;">Created</td><td style="padding:8px 0;">{{ created_at }}</td></tr>
  <tr><td style="padding:8px 12px 8px 0;font-weight:600;color:#57534E;">Alert ID</td><td style="padding:8px 0;">{{ alert_id }}</td></tr>
</table>
"""

_ALERT_EMAIL_TEXT = """\
Baseline alert: {{ severity.upper() }}

Title: {{ title }}
Description: {{ description or "No description provided." }}
Status: {{ status }}
Asset: {{ asset_id }}
Created: {{ created_at }}
Alert ID: {{ alert_id }}
"""

_ALERT_WHATSAPP_TEXT = """\
🚨 *{{ severity.upper() }} Alert*

*{{ title }}*
{{ description or "No description." }}

Status: {{ status }}
Asset: {{ asset_id }}
Time: {{ created_at }}
"""


def _get_jinja_env() -> Environment:
    loader = BaseLoader()
    env = Environment(loader=loader, autoescape=True)
    return env


def render_alert_template(
        alert: Alert,
        template_name: str = "alert_email.html",
) -> Dict[str, Optional[str]]:
    """Render both HTML and text versions of an alert notification."""
    env = _get_jinja_env()

    ctx = {
        "alert_id": str(alert.id),
        "asset_id": str(alert.asset_id),
        "severity": alert.severity.value,
        "status": alert.status.value,
        "title": alert.title,
        "description": alert.description,
        "created_at": alert.created_at.isoformat() if alert.created_at else "",
    }

    if template_name == "alert_email.html":
        html_template = env.from_string(_ALERT_EMAIL_HTML)
        text_template = env.from_string(_ALERT_EMAIL_TEXT)
        return {
            "html": email_brand.wrap_html(f"{ctx['severity'].upper()} alert: {alert.title}",
                                          html_template.render(ctx), preheader=alert.title or ""),
            "text": text_template.render(ctx) + email_brand.TEXT_FOOTER,
        }

    # WhatsApp / plain text
    text_template = env.from_string(_ALERT_WHATSAPP_TEXT)
    return {
        "html": None,
        "text": text_template.render(ctx),
    }


def sms_text(alert: Alert) -> str:
    """Short plain-text form for SMS (no markup, single segment where possible)."""
    return f"Baseline {alert.severity.value.upper()}: {alert.title} (asset {str(alert.asset_id)[:8]})"


def teams_card(alert: Alert) -> dict:
    return {
        "@type": "MessageCard",
        "@context": "https://schema.org/extensions",
        "summary": alert.title,
        "themeColor": "B91C1C" if alert.severity.value == "critical" else "D97706",
        "title": f"{alert.severity.value.upper()}: {alert.title}",
        "text": alert.description or "No description provided.",
    }


def slack_message(alert: Alert) -> dict:
    return {"text": f"*{alert.severity.value.upper()}* {alert.title}\n{alert.description or 'No description provided.'}"}


# ── Channel Dispatch ─────────────────────────────────────────────────

def zoho_mail_configured() -> bool:
    from services.shared.zoho_oauth import refresh_configured

    has_token = bool(settings.zoho_access_token) or refresh_configured(
        settings.zoho_client_id, settings.zoho_client_secret, settings.zoho_refresh_token)
    return bool(settings.zoho_mail_account_id and settings.zoho_mail_from_address and has_token)


async def _send_email_smtp(to: str, subject: str, body: str, html: Optional[str] = None) -> bool:
    import asyncio

    from services.shared import mailer

    try:
        await asyncio.to_thread(mailer.send_mail, [to], subject, body, (), html)
        logger.info("Email sent via SMTP to %s", to)
        return True
    except mailer.MailError as exc:
        logger.error("SMTP delivery to %s failed: %s", to, exc)
        return False


async def send_email(
        to: str,
        subject: str,
        body: str,
        html_body: Optional[str] = None,
) -> bool:
    """Send an alert e-mail. Returns True on success.

    1. Zoho Mail API, when ZOHO_MAIL_ACCOUNT_ID and ZOHO_MAIL_FROM_ADDRESS
       are set with a refresh token (or a static access token).
    2. Otherwise SMTP (the same SMTP_* settings scheduled reports use, for
       example smtp.zoho.eu with an app password).
    3. Otherwise a clear warning is logged and False returned.
    """
    if not zoho_mail_configured():
        from services.shared import mailer

        if mailer.mail_configured():
            return await _send_email_smtp(to, subject, body, html_body)
        logger.warning("No e-mail channel configured (Zoho Mail API or SMTP); skipping email to %s", to)
        return False

    from services.shared.zoho_oauth import ZohoAuthError, access_token

    url = f"{settings.zoho_mail_api_url}/accounts/{settings.zoho_mail_account_id}/messages"
    payload = {
        "fromAddress": settings.zoho_mail_from_address,
        "toAddress": to,
        "subject": subject,
        "content": html_body or body,
        "mailFormat": "html" if html_body else "plaintext",
        "askReceipt": "no",
    }

    try:
        async with httpx.AsyncClient(timeout=settings.webhook_timeout_seconds) as client:
            token = await access_token(
                client, accounts_url=settings.zoho_accounts_url, client_id=settings.zoho_client_id,
                client_secret=settings.zoho_client_secret, refresh_token=settings.zoho_refresh_token,
                static_token=settings.zoho_access_token)
            headers = {"Authorization": f"Zoho-oauthtoken {token}", "Content-Type": "application/json"}
            response = await client.post(url, json=payload, headers=headers)
            if response.status_code in (200, 201):
                logger.info("Email sent via Zoho Mail to %s", to)
                return True
            logger.error("Zoho Mail API error sending to %s: %s, %s", to, response.status_code, response.text[:300])
            return False
    except ZohoAuthError as exc:
        logger.error("Zoho Mail authentication failed for %s: %s", to, exc)
        return False
    except Exception as exc:
        logger.error("Failed to send email via Zoho Mail to %s: %s", to, exc)
        return False


async def send_whatsapp(
        phone_number: str,
        message: str,
) -> bool:
    """Send WhatsApp message via Zoho CRM → Meta Business API."""
    from services.shared.zoho_oauth import ZohoAuthError, access_token, refresh_configured

    if not (settings.zoho_access_token or refresh_configured(
            settings.zoho_client_id, settings.zoho_client_secret, settings.zoho_refresh_token)):
        logger.warning("Zoho credentials not configured; skipping WhatsApp to %s", phone_number)
        return False

    url = settings.zoho_whatsapp_api_url
    payload = {
        "to": [{"user_phone": phone_number}],
        "template": {
            "namespace": "baseline_alerts",
            "name": "alert_notification",
            "language": {"code": "en"},
            "body": [{"text": message}],
        },
    }

    try:
        async with httpx.AsyncClient(timeout=settings.webhook_timeout_seconds) as client:
            try:
                token = await access_token(
                    client, accounts_url=settings.zoho_accounts_url, client_id=settings.zoho_client_id,
                    client_secret=settings.zoho_client_secret, refresh_token=settings.zoho_refresh_token,
                    static_token=settings.zoho_access_token)
            except ZohoAuthError as exc:
                logger.error("Zoho authentication failed for WhatsApp to %s: %s", phone_number, exc)
                return False
            headers = {"Authorization": f"Zoho-oauthtoken {token}", "Content-Type": "application/json"}
            response = await client.post(url, json=payload, headers=headers)
            if response.status_code in (200, 201, 202):
                logger.info("WhatsApp message sent to %s", phone_number)
                return True
            logger.error(
                "WhatsApp API error for %s: %s  -  %s",
                phone_number,
                response.status_code,
                response.text,
            )
            return False
    except Exception as exc:
        logger.error("Failed to send WhatsApp to %s: %s", phone_number, exc)
        return False


async def send_webhook(
        url: str,
        payload: dict,
        headers: Optional[Dict[str, str]] = None,
) -> bool:
    """POST payload to webhook URL via httpx. Returns True on success."""
    default_headers = {"Content-Type": "application/json"}
    if headers:
        default_headers.update(headers)

    for attempt in range(1, settings.webhook_retry_count + 1):
        try:
            async with httpx.AsyncClient(timeout=settings.webhook_timeout_seconds) as client:
                response = await client.post(url, json=payload, headers=default_headers)
                if response.status_code < 500:
                    logger.info(
                        "Webhook delivered to %s (HTTP %s, attempt %s)",
                        url,
                        response.status_code,
                        attempt,
                    )
                    return True
                logger.warning(
                    "Webhook attempt %s for %s returned HTTP %s",
                    attempt,
                    url,
                    response.status_code,
                )
        except Exception as exc:
            logger.error("Webhook attempt %s for %s failed: %s", attempt, url, exc)

        if attempt < settings.webhook_retry_count:
            await asyncio.sleep(2 ** attempt)  # exponential backoff

    logger.error("Webhook failed after %s attempts: %s", settings.webhook_retry_count, url)
    return False


async def dispatch_alert(
        alert: Alert,
        channels: List[NotificationChannel],
        webhook_url: Optional[str] = None,
        recipient_email: Optional[str] = None,
        recipient_phone: Optional[str] = None,
        teams_webhook_url: Optional[str] = None,
        slack_webhook_url: Optional[str] = None,
) -> Dict[str, bool]:
    """Dispatch an alert through all configured notification channels."""
    rendered = render_alert_template(alert)
    results: Dict[str, bool] = {}

    for channel in channels:
        if channel == NotificationChannel.EMAIL:
            if recipient_email:
                results["email"] = await send_email(
                    to=recipient_email,
                    subject=f"[{alert.severity.value.upper()}] {alert.title}",
                    body=rendered["text"] or "",
                    html_body=rendered["html"],
                )
            else:
                logger.warning("No recipient email configured; skipping EMAIL")
                results["email"] = False

        elif channel == NotificationChannel.WHATSAPP:
            if recipient_phone and settings.sms_provider == "twilio" and settings.twilio_whatsapp_from:
                from app.services.sms import get_provider

                results["whatsapp"] = await get_provider().send(recipient_phone, rendered["text"] or alert.title,
                                                                whatsapp=True)
            elif recipient_phone:
                results["whatsapp"] = await send_whatsapp(
                    phone_number=recipient_phone,
                    message=rendered["text"] or alert.title,
                )
            else:
                logger.warning("No recipient phone configured; skipping WHATSAPP")
                results["whatsapp"] = False

        elif channel == NotificationChannel.SMS:
            if recipient_phone:
                from app.services.sms import send_sms

                results["sms"] = await send_sms(recipient_phone, sms_text(alert))
            else:
                logger.warning("No recipient phone configured; skipping SMS")
                results["sms"] = False

        elif channel == NotificationChannel.WEBHOOK:
            if webhook_url:
                payload = {
                    "alert_id": str(alert.id),
                    "asset_id": str(alert.asset_id),
                    "severity": alert.severity.value,
                    "status": alert.status.value,
                    "title": alert.title,
                    "description": alert.description,
                    "escalation_count": alert.escalation_count,
                    "timestamp": alert.created_at.isoformat() if alert.created_at else None,
                }
                results["webhook"] = await send_webhook(webhook_url, payload)
            else:
                logger.warning("No webhook_url configured; skipping WEBHOOK")
                results["webhook"] = False

        elif channel == NotificationChannel.IN_APP:
            # In-app notifications are stored in the timeline
            results["in_app"] = True

        elif channel == NotificationChannel.TEAMS:
            results["teams"] = await send_webhook(teams_webhook_url, teams_card(alert)) if teams_webhook_url else False

        elif channel == NotificationChannel.SLACK:
            results["slack"] = await send_webhook(slack_webhook_url, slack_message(alert)) if slack_webhook_url else False

    return results