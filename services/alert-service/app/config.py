"""
Alert Service Configuration

Extends SharedSettings with alert-service specific settings.
"""

from __future__ import annotations

from functools import lru_cache

from services.shared.utils.settings import SharedSettings


class Settings(SharedSettings):
    """Alert-service specific settings."""

    service_name: str = "alert-service"
    port: int = 8005

    # Escalation defaults
    default_escalation_delay_minutes: int = 15
    max_escalation_count: int = 3

    # Zoho integration  -  the only external notification channel. WhatsApp
    # goes via Zoho CRM's WhatsApp actions; email goes via Zoho Mail's API
    # (replacing raw SMTP, which was never actually configured). Both
    # reuse zoho_access_token, since a single Zoho OAuth token can carry
    # scopes for multiple Zoho products (ZohoMail.messages.CREATE +
    # WhatsApp)  -  the specific scopes need to be granted when real
    # credentials are issued (still pending from the client per project
    # notes).
    zoho_crm_api_url: str = "https://www.zohoapis.com/crm/v7"
    zoho_whatsapp_api_url: str = "https://www.zohoapis.com/crm/v7/Messages/actions/send-whatsapp"
    zoho_mail_api_url: str = "https://mail.zoho.com/api"
    zoho_mail_account_id: str = ""  # Zoho Mail account ID  -  pending client credentials
    zoho_mail_from_address: str = ""  # sender address for the Zoho Mail account above
    zoho_access_token: str = ""
    # Preferred: a refresh token (Zoho Self Client) so the hourly access
    # token is renewed automatically (services/shared/zoho_oauth.py).
    zoho_accounts_url: str = "https://accounts.zoho.com"
    zoho_client_id: str = ""
    zoho_client_secret: str = ""
    zoho_refresh_token: str = ""

    # Webhook defaults (still used by AlertPolicy.webhook_url  -  e.g. a
    # Slack/PagerDuty-style integration configured per escalation policy;
    # unrelated to the Zoho channels above)
    webhook_timeout_seconds: int = 10
    webhook_retry_count: int = 3

    # SMS / WhatsApp via a provider abstraction (app/services/sms.py)
    sms_provider: str = "none"  # none | twilio
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    twilio_whatsapp_from: str = ""

    # Alerts with the same asset and category inside this window form one
    # group; only the first alert in a group sends notifications.
    alert_group_window_minutes: int = 30

    # Template paths
    alert_email_template: str = "alert_email.html"
    alert_whatsapp_template: str = "alert_whatsapp.txt"



@lru_cache()
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()