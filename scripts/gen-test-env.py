#!/usr/bin/env python3
"""Generate a throwaway .env.e2e from the key list below (TEMPLATE) for local end-to-end tests.

Every CHANGE_ME value gets a fresh random secret, derived URLs are rebuilt so
they agree, and the public origin points at https://localhost. The real .env
is never read or written. Usage: python3 scripts/gen-test-env.py [out]
"""
import re, secrets, sys, pathlib

# Every variable the stack reads, with its default. CHANGE_ME values get random
# test secrets. Keep this in step with docker-compose.yml when adding keys.
TEMPLATE = r"""# =============================================================================
# Baseline: environment template
# Copy to .env (git-ignored) and replace every CHANGE_ME value.
# Generate random values with:  openssl rand -base64 48 | tr -d '\n/+=' | cut -c1-64
# Do not use "$" in values: docker compose treats it as a variable
# (write "$$" if you must).
# =============================================================================

ENVIRONMENT=production

# --- Public endpoint ---------------------------------------------------------
DOMAIN_NAME=baseline.example.com
PUBLIC_ORIGIN=https://baseline.example.com
LETSENCRYPT_EMAIL=ops@example.com
# true = use the Let's Encrypt staging CA (for testing the flow)
LETSENCRYPT_STAGING=false

# --- Keys (three separate secrets, each at least 32 characters) --------------
# Signs and verifies every JWT (auth-service, all services, Kong).
JWT_SECRET_KEY=CHANGE_ME_jwt_signing_key_64_chars
# Encrypts TOTP secrets at rest (AES-256-GCM). Must differ from JWT_SECRET_KEY.
MFA_ENCRYPTION_KEY=CHANGE_ME_mfa_encryption_key_64_chars
# Previous SECRET_KEY. Set only while migrating MFA enrolments made before the key split.
LEGACY_MFA_ENCRYPTION_KEY=
# Shared secret for service-to-service calls (X-Internal-Token header).
INTERNAL_SERVICE_TOKEN=CHANGE_ME_internal_service_token_64_chars
JWT_ALGORITHM=HS256
# Name shown for the platform operator in Settings > Organisation until an
# administrator edits it there.
ORGANIZATION_NAME=
AUTH_ACCESS_TOKEN_EXPIRE_MINUTES=30
AUTH_REFRESH_TOKEN_EXPIRE_DAYS=7

# --- First platform administrator (used only while none exists) -------------
# The account must set a new password and enrol MFA at first sign-in.
# Remove these two lines after the first start.
BOOTSTRAP_ADMIN_EMAIL=admin@example.com
BOOTSTRAP_ADMIN_PASSWORD=CHANGE_ME_at_least_12_chars

# --- PostgreSQL / TimescaleDB ------------------------------------------------
POSTGRES_USER=baseline_admin
POSTGRES_PASSWORD=CHANGE_ME_postgres_password
# Password for baseline_app, the non-owner role the services use (RLS applies to it).
APP_DB_PASSWORD=CHANGE_ME_app_db_password
# Password for the streaming-replication role used by the standby and backups.
REPLICATION_PASSWORD=CHANGE_ME_replication_password
POSTGRES_DB=baseline_metadata
METRICS_DB=baseline_metrics
DATABASE_URL=postgresql+asyncpg://baseline_admin:CHANGE_ME_postgres_password@timescaledb:5432/baseline_metadata
METRICS_DATABASE_URL=postgresql+asyncpg://baseline_admin:CHANGE_ME_postgres_password@timescaledb:5432/baseline_metrics
AUTH_DATABASE_URL=postgresql+asyncpg://baseline_admin:CHANGE_ME_postgres_password@timescaledb:5432/baseline_metadata

# --- Redis (password required) -----------------------------------------------
REDIS_PASSWORD=CHANGE_ME_redis_password
REDIS_HOST=redis
REDIS_PORT=6379
REDIS_URL=redis://:CHANGE_ME_redis_password@redis:6379/0
SESSION_REDIS_URL=redis://:CHANGE_ME_redis_password@redis:6379/0
CELERY_BROKER_URL=redis://:CHANGE_ME_redis_password@redis:6379/1
CELERY_RESULT_BACKEND=redis://:CHANGE_ME_redis_password@redis:6379/2

# --- MinIO -------------------------------------------------------------------
MINIO_ROOT_USER=baseline
MINIO_ROOT_PASSWORD=CHANGE_ME_minio_password
MINIO_HOST=minio
MINIO_PORT=9000
MINIO_ENDPOINT=minio:9000
MINIO_PUBLIC_URL=https://baseline.example.com
MINIO_PUBLIC_ENDPOINT=baseline.example.com/minio
MINIO_BUCKET_UPLOADS=uploads
MINIO_BUCKET_REPORTS=reports
MINIO_BUCKET_SCRIPTS=scripts
# Largest upload accepted, in MB. One setting, applied by nginx
# (client_max_body_size), Kong (request-size-limiting) and upload-service.
MAX_UPLOAD_SIZE_MB=500
# Raw uploaded diagnostic files are kept 13 months (NFR-7.2-4)
UPLOAD_RETENTION_DAYS=395

# --- Microsoft Entra ID SSO (leave empty to disable SSO) ---------------------
AUTH_FRONTEND_URL=https://baseline.example.com
AUTH_MICROSOFT_TENANT_ID=
AUTH_MICROSOFT_CLIENT_ID=
AUTH_MICROSOFT_CLIENT_SECRET=
AUTH_MICROSOFT_REDIRECT_URI=https://baseline.example.com/api/v1/auth/microsoft/callback

# --- Notifications (Zoho) ----------------------------------------------------
# Alert e-mails use the Zoho Mail API (reports use SMTP, below). Prefer the
# refresh token variables in the CRM section (ZOHO_CLIENT_ID, ZOHO_CLIENT_SECRET,
# ZOHO_REFRESH_TOKEN, ZOHO_ACCOUNTS_URL): the services renew the one-hour access
# token themselves. ZOHO_ACCESS_TOKEN is a fallback that stops working after an
# hour. EU accounts: ZOHO_MAIL_API_URL=https://mail.zoho.eu/api and
# ZOHO_ACCOUNTS_URL=https://accounts.zoho.eu. If the API is not configured or a
# send fails, alerts fall back to the SMTP settings below.
ZOHO_ACCESS_TOKEN=
ZOHO_MAIL_ACCOUNT_ID=
ZOHO_MAIL_FROM_ADDRESS=alerts@example.com
WEBHOOK_SECRET=CHANGE_ME_webhook_secret

# --- Observability -----------------------------------------------------------
GRAFANA_ADMIN_USER=admin
GRAFANA_ADMIN_PASSWORD=CHANGE_ME_grafana_password
GF_SERVER_ROOT_URL=http://localhost:3000
ELASTIC_PASSWORD=CHANGE_ME_elastic_password
KIBANA_PASSWORD=CHANGE_ME_kibana_password
FILEBEAT_PASSWORD=CHANGE_ME_filebeat_password
GRAFANA_ES_PASSWORD=CHANGE_ME_grafana_es_password
ES_JAVA_OPTS=-Xms512m -Xmx512m

# Web application firewall mode at the nginx edge: On (block), DetectionOnly (log only) or Off
WAF_MODE=On
# Strict-Transport-Security. max-age=0 while the certificate is self-signed
# (browsers can accept the warning, and a cached long policy is cleared on
# the next HTTPS response they accept). After a CA or Let's Encrypt
# certificate is installed, set: max-age=63072000; includeSubDomains
HSTS_HEADER=max-age=0

# --- Backups and failover ----------------------------------------------------
# Base + logical backups every N hours into the "backups" volume (copy it
# offsite). WAL is archived continuously, so restore to any point is possible.
BACKUP_INTERVAL_HOURS=24
BACKUP_RETENTION_DAYS=14
# Seconds the primary database must be unreachable before the standby is promoted.
FAILOVER_AFTER_SECONDS=30

# --- Scheduled report e-mail (SMTP). Leave SMTP_HOST empty to disable ---------
# Zoho Mail (EU data centre): smtp.zoho.eu, port 587 with STARTTLS (or 465 with
# SMTP_SSL=true and SMTP_STARTTLS=false). Use the full mailbox address as the
# username and a Zoho app password (My Account > Security > App Passwords),
# not the account password. SMTP_FROM must be that mailbox or an alias of it.
# Accounts on zoho.com use smtp.zoho.com instead.
SMTP_HOST=smtp.zoho.eu
SMTP_PORT=587
SMTP_USERNAME=reports@example.com
SMTP_PASSWORD=
SMTP_FROM=reports@example.com
SMTP_STARTTLS=true
SMTP_SSL=false

# --- SMS and WhatsApp alerts (Twilio). none disables them ---------------------
SMS_PROVIDER=none
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=
TWILIO_FROM_NUMBER=
TWILIO_WHATSAPP_FROM=

# --- Zoho CRM sync of client WhatsApp numbers ---------------------------------
# Use either a refresh token (with client id and secret) or ZOHO_ACCESS_TOKEN.
ZOHO_CRM_API_URL=https://www.zohoapis.com/crm/v7
ZOHO_ACCOUNTS_URL=https://accounts.zoho.com
ZOHO_CLIENT_ID=
ZOHO_CLIENT_SECRET=
ZOHO_REFRESH_TOKEN=
ZOHO_CRM_MODULE=Accounts
ZOHO_CRM_WHATSAPP_FIELD=WhatsApp_Number
ZOHO_DEFAULT_COUNTRY_CODE=
# 0 = manual sync only
ZOHO_CRM_SYNC_INTERVAL_MINUTES=0

# --- SIEM export of the audit trail (auth-service) ---------------------------
# Off unless SIEM_ENABLED=true. Transports: syslog, webhook (comma list).
# Formats: cef (ArcSight CEF), json, rfc5424. Delivery is at least once;
# collectors de-duplicate on the event id. Syslog defaults to TLS on 6514;
# use tcp or udp (port 514) only on a trusted network.
SIEM_ENABLED=false
SIEM_TRANSPORTS=syslog
SIEM_FORMAT=cef
SIEM_SYSLOG_HOST=
SIEM_SYSLOG_PORT=6514
SIEM_SYSLOG_PROTOCOL=tls
SIEM_SYSLOG_CA_FILE=
SIEM_WEBHOOK_URL=
SIEM_WEBHOOK_SECRET=
SIEM_BATCH_SIZE=500
SIEM_INTERVAL_SECONDS=15
SIEM_BACKFILL=false
"""

root = pathlib.Path(__file__).resolve().parent.parent
out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else root / ".env.e2e"
src = TEMPLATE.splitlines()
tok = lambda n=48: secrets.token_urlsafe(n).replace("-", "a").replace("_", "b")[:n]
vals = {}
for line in src:
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.split("=", 1)
        vals[k] = v
for k, v in list(vals.items()):
    if "CHANGE_ME" in v and "URL" not in k:
        vals[k] = tok(64 if "KEY" in k or "TOKEN" in k else 32)
pg, rp = vals["POSTGRES_PASSWORD"], vals["REDIS_PASSWORD"]
u = vals["POSTGRES_USER"]
db = lambda name: f"postgresql+asyncpg://{u}:{pg}@timescaledb:5432/{name}"
vals.update({
    "ENV_FILE": out.name,
    "ENVIRONMENT": "development",
    "DOMAIN_NAME": "localhost",
    "PUBLIC_ORIGIN": "https://localhost",
    "MINIO_PUBLIC_URL": "https://localhost",
    "MINIO_PUBLIC_ENDPOINT": "localhost/minio",
    "AUTH_FRONTEND_URL": "https://localhost",
    "AUTH_MICROSOFT_REDIRECT_URI": "https://localhost/api/v1/auth/microsoft/callback",
    "BOOTSTRAP_ADMIN_EMAIL": "e2e-admin@example.com",
    "BOOTSTRAP_ADMIN_PASSWORD": "E2e!" + tok(20),
    "DATABASE_URL": db(vals["POSTGRES_DB"]),
    "AUTH_DATABASE_URL": db(vals["POSTGRES_DB"]),
    "METRICS_DATABASE_URL": db(vals["METRICS_DB"]),
    "REDIS_URL": f"redis://:{rp}@redis:6379/0",
    "SESSION_REDIS_URL": f"redis://:{rp}@redis:6379/0",
    "CELERY_BROKER_URL": f"redis://:{rp}@redis:6379/1",
    "CELERY_RESULT_BACKEND": f"redis://:{rp}@redis:6379/2",
})
assert not any("CHANGE_ME" in v for v in vals.values())
out.write_text("# Generated by scripts/gen-test-env.py, throwaway test values only\n"
               + "".join(f"{k}={v}\n" for k, v in vals.items()))
out.chmod(0o600)
print(f"wrote {out} ({len(vals)} keys)")
