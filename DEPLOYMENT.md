# Baseline: Deployment and Operations Guide

This guide covers a production install of the Docker stack on one Linux server, the TLS certificate, the settings and secrets the stack needs, the web application firewall, and day-to-day backup, restore and failover. Read `AUDIT.md` section 8 for the known limitations that apply to this release.

## 1. Server requirements

- Linux with Docker Engine 24 or later and the Compose v2 plugin.
- At least 4 CPU cores, 16 GB RAM and 100 GB of disk. Elasticsearch, two database nodes and the backups are the largest users. Keep at least 20% of the disk free, because PostgreSQL and the WAL archive stop accepting writes when the disk fills. Docker stores everything, including every data volume, under `/var/lib/docker`, so that path must sit on the large disk. The limits that keep disk use bounded, and the recovery steps for a full disk, are in `ops/DISK RECOVERY.md`.
- A public DNS name (for example `baseline.client.com`) pointing at the server, with ports 80 and 443 open. Every other port stays closed to the internet.

## 2. First install

1. Clone the repository on the server and copy the prepared `.env` into the repo folder (it is not in git): for example `scp .env operator@<server>:baseline/.env`, then `chmod 600 .env`.
2. Fill in `.env` (section 4). Every secret the stack owns must be hex: `openssl rand -hex 32`. Do not use `$` in any value, and do not rotate Zoho, Microsoft SSO, SMTP or Twilio values (those come from the provider).
3. Build and start: `make build && make up`.
4. Check that everything is healthy: `make status`. One-off jobs (`*-migrate`, `minio-init`, `elasticsearch-setup`) exit with code 0; every other container reports healthy.
5. Sign in at `https://<DOMAIN_NAME>` with `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD`. You must set a new password that meets the password policy (12 characters minimum by default) and enrol MFA. Then remove the two `BOOTSTRAP_ADMIN_*` lines from `.env`.

## 3. TLS certificate (Let's Encrypt)

This deployment uses the public name **baseline.example.com**.

| Item | Value |
|---|---|
| Domain | `baseline.example.com` |
| Application server | `192.168.7.191` (client internal network) |
| Gateway / router | `192.168.7.1` |
| Public IP | `197.149.89.158` |
| DNS | A record for `baseline.example.com` must resolve to `197.149.89.158` |

Only nginx publishes ports 80 and 443. Databases, Redis, MinIO, Grafana, Kibana, Prometheus and Elasticsearch listen on `127.0.0.1` or on the internal Docker network and must never be forwarded from the public IP.

### 3.1 Temporary self-signed certificate

Until a real Let's Encrypt certificate exists, `nginx/docker-entrypoint.sh` writes a 30-day self-signed certificate for `DOMAIN_NAME` and points nginx at it. Browsers show a warning that can be accepted ("Proceed anyway" in Chrome and Edge, "Advanced" in Safari). While that certificate is in use, nginx sends `Strict-Transport-Security: max-age=0`. A long max-age together with a certificate the browser does not trust hides that button and blocks the site.

An earlier release sent `max-age=63072000; includeSubDomains` (two years, including subdomains) even on the self-signed certificate. A browser that already stored that policy will not connect, and so will not see `max-age=0`, until the stored policy is deleted once:

1. Chrome: open `chrome://net-internals/#hsts`. Edge: open `edge://net-internals/#hsts`.
2. Under "Delete domain security policies", enter `baseline.example.com` and delete it.
3. Open `https://baseline.example.com/` and accept the certificate warning.

The `max-age=0` response then keeps the policy cleared. Safari has no equivalent page; delete the site's HSTS entry from the browser's HSTS store (or use a profile that has not visited the host) before accepting the certificate.

`http://baseline.example.com/` is answered by nginx on port 80 with a **302** redirect to `https://baseline.example.com/...`. It is a temporary redirect so browsers do not cache it the way they cache a 301. The application is not served over HTTP: the refresh cookie is `Secure` (HTTPS-only), and the Microsoft sign-in state cookie is `Secure` outside local development, so sign-in only works after the HTTPS certificate has been accepted. Port 80 also serves `/.well-known/acme-challenge/` for Let's Encrypt.

Do not set a long `HSTS_HEADER` until a publicly trusted certificate is installed and will stay in place. The entrypoint ignores a long value and keeps sending `max-age=0` for as long as it is serving the self-signed certificate. Treat that certificate as a stopgap. If the stack runs more than 30 days on it, recreate nginx to get a fresh one:

```
docker compose up -d --force-recreate nginx
```

### 3.2 `.env` values for certificates

| Variable | Value for this deployment |
|---|---|
| `DOMAIN_NAME` | `baseline.example.com` |
| `PUBLIC_ORIGIN` | `https://baseline.example.com` |
| `LETSENCRYPT_EMAIL` | `admin@baseline.example.com` (expiry notices go here) |
| `LETSENCRYPT_STAGING` | `false` for the real certificate; `true` only while testing the flow |
| `HSTS_HEADER` | `max-age=0` (the default) while the certificate is self-signed or not yet trusted, including a Let's Encrypt staging certificate. After the production certificate is in use and will stay in place, set `max-age=63072000; includeSubDomains` and recreate nginx |

`AUTH_FRONTEND_URL`, `MINIO_PUBLIC_URL` and `MINIO_PUBLIC_ENDPOINT` must use the same domain. The prepared `.env` already derives them from `DOMAIN_NAME`.

### 3.3 Option A: HTTP-01 (preferred)

The `certbot` container (`certbot/Dockerfile`) uses the HTTP-01 webroot method. It writes the challenge into the shared `certbot_www` volume; nginx serves that volume at `/.well-known/acme-challenge/`. Certificates land in the shared `letsencrypt` volume. nginx reloads every 6 hours (`CERT_RELOAD_INTERVAL`, default 21600) and switches to the new certificate without a restart.

**What the client's network admin must do**

1. Confirm the DNS A record for `baseline.example.com` points at `197.149.89.158` (`dig +short baseline.example.com` must return that address).
2. On the gateway `192.168.7.1`, forward **only** TCP ports **80** and **443** from `197.149.89.158` to `192.168.7.191`. Forward nothing else. Databases and admin tools stay unreachable from the internet.

**Issue the certificate**

1. With the stack running and those ports forwarded, watch the certbot logs:
   ```
   docker logs -f baseline-certbot
   ```
   On first start it waits about 20 seconds (`CERTBOT_INITIAL_DELAY`) for nginx, then runs `certbot certonly --webroot`. Success looks like a line that the certificate was issued or is not due for renewal.
2. Force nginx to load it at once (otherwise wait up to 6 hours):
   ```
   docker compose exec nginx nginx -s reload
   ```
3. Check from a machine that can reach the public IP:
   ```
   curl -vI https://baseline.example.com 2>&1 | grep -Ei 'HTTP/|issuer|expire|subject'
   ```
   The issuer must be Let's Encrypt, not the self-signed temporary certificate.

**Force a retry** if the first attempt failed (for example the forward was not yet in place):

```
docker compose restart certbot
docker logs -f baseline-certbot
docker compose exec nginx nginx -s reload
```

A staging trial (does not use the production rate limit, and browsers will not trust the certificate): set `LETSENCRYPT_STAGING=true`, run `docker compose up -d --force-recreate certbot`, confirm success, then set `LETSENCRYPT_STAGING=false`, delete the staging certificate and recreate:

```
docker compose run --rm --entrypoint certbot certbot delete --cert-name baseline.example.com --non-interactive
docker compose up -d --force-recreate certbot
docker compose exec nginx nginx -s reload
```

### 3.4 Option B: DNS-01 (when ports 80 and 443 cannot be forwarded)

The repository's certbot image only supports HTTP-01. If the gateway cannot forward those ports, use DNS-01 by hand with access to the `example.com` DNS zone.

1. On the server, with the stack up so the `letsencrypt` volume exists, run an interactive DNS challenge (install `certbot` on the host, or use a one-off container that shares the volume):
   ```
   docker compose run --rm --entrypoint certbot certbot certonly --manual --preferred-challenges dns \
     --agree-tos --no-eff-email --email admin@baseline.example.com -d baseline.example.com
   ```
2. When prompted, create the TXT record `_acme-challenge.baseline.example.com` with the value certbot prints. Wait until `dig +short TXT _acme-challenge.baseline.example.com` returns that value, then press Enter.
3. Reload nginx: `docker compose exec nginx nginx -s reload`.
4. Renewal is **not** automatic for a manual DNS challenge. Before expiry (Let's Encrypt certificates last 90 days), repeat the same command, or give the operators a DNS API so certbot can renew unattended. Prefer Option A whenever the two ports can be forwarded.

### 3.5 Renewal

With Option A, renewal is automatic. The certbot container's cron runs every 12 hours (`certbot renew --quiet --webroot`). Certificates are renewed when they have fewer than 30 days left, so typically every 60 to 90 days. **Port 80 must stay forwarded** for HTTP-01 renewals. nginx picks up a renewed certificate on its next 6-hourly reload, or immediately with `docker compose exec nginx nginx -s reload`.

Confirm renewals about once a month: `docker logs baseline-certbot` and `docker compose exec nginx nginx -s reload` after a successful renew if you want the new certificate live at once.

### 3.6 Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| `curl` to port 80 times out from the internet | Ports 80/443 are not forwarded to `192.168.7.191` | Ask the network admin to add the two forwards only |
| `NXDOMAIN` or the wrong address from `dig +short baseline.example.com` | DNS A record missing or wrong | Point it at `197.149.89.158` and wait for TTL |
| Certbot log: connection refused / timeout during HTTP-01 | Forward or firewall still blocking port 80 | Fix the forward, then `docker compose restart certbot` |
| Certbot log: rate limited | Too many failed or staging-to-production attempts | Wait for the Let's Encrypt window, or finish the staging trial first (section 3.3) |
| Browser shows the self-signed certificate after a successful issue | nginx has not reloaded yet | `docker compose exec nginx nginx -s reload` |
| Chrome or Edge blocks the certificate warning and will not offer "Proceed anyway" | The browser stored the old two-year HSTS policy (`max-age=63072000; includeSubDomains`) | Delete `baseline.example.com` at `chrome://net-internals/#hsts` (Edge: `edge://net-internals/#hsts`), then reload HTTPS. While the certificate is self-signed the server sends `max-age=0`, so the policy stays cleared |
| `http://baseline.example.com/` does not open the app | Port 80 redirects to HTTPS. A cached HSTS policy, or a cached 301 from the previous config, skips that response | After the HSTS delete above, `http://` returns 302 to `https://`. Sign-in stays on HTTPS because the refresh cookie is Secure |
| Chrome blocks with HSTS after a later return to the self-signed certificate | `HSTS_HEADER` was set to a long max-age while a trusted certificate was in use, and the browser stored it | Keep serving the trusted certificate, or delete the HSTS policy in the browser and set `HSTS_HEADER=max-age=0` before using the self-signed certificate again |

### 3.7 Certificate from another CA

If the client supplies a certificate, place `fullchain.pem`, `privkey.pem` and `chain.pem` in the `letsencrypt` volume under `live/baseline.example.com/` and reload nginx. Leave the certbot container stopped in that case, and renew by hand before it expires.

## 4. Settings and secrets

All values live in the server `.env` (git-ignored, `chmod 600`). There is no tracked template: the `.env` lists every variable, and each secret has a comment saying it is safe to rotate and which other lines must change with it. Every secret is hex (`openssl rand -hex 32`), never base64, because base64 can contain `/`, `+` and `=` which break the database and Redis URLs. Never put `$` in a value.

Passwords that must agree: `POSTGRES_PASSWORD` is also inside `DATABASE_URL`, `AUTH_DATABASE_URL` and `METRICS_DATABASE_URL`; `REDIS_PASSWORD` is also inside `REDIS_URL`, `SESSION_REDIS_URL`, `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND`. Database, MinIO, Grafana and Elasticsearch passwords are stored in their volumes when first created, so changing them in `.env` on a running stack also needs the change inside that service (or a clean `docker compose down -v`, which deletes all data).

### 4.1 Values this release requires that older `.env` files lack

The stack refuses to start without these. Add them to any `.env` created before October 2026:

| Variable | Purpose |
|---|---|
| `APP_DB_PASSWORD` | Password of `baseline_app`, the non-owner database role the services use. Row-level security applies to it |
| `REPLICATION_PASSWORD` | Streaming replication and backups |
| `REDIS_PASSWORD` | Redis now requires a password. Also update the password inside `REDIS_URL`, `SESSION_REDIS_URL`, `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND` |
| `JWT_SECRET_KEY` | Replaces `SECRET_KEY` and `AUTH_SECRET_KEY` |
| `MFA_ENCRYPTION_KEY` | Encrypts TOTP secrets. Must differ from `JWT_SECRET_KEY` |
| `LEGACY_MFA_ENCRYPTION_KEY` | Only during migration: the old `SECRET_KEY`, so existing MFA enrolments keep working |
| `INTERNAL_SERVICE_TOKEN` | Service-to-service authentication |
| `ELASTIC_PASSWORD`, `KIBANA_PASSWORD`, `FILEBEAT_PASSWORD`, `GRAFANA_ES_PASSWORD` | Elasticsearch security |
| `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` | First platform administrator (remove after first sign-in) |
| `PUBLIC_ORIGIN`, `DOMAIN_NAME`, `LETSENCRYPT_EMAIL`, `LETSENCRYPT_STAGING` | Public endpoint and TLS |
| `MINIO_ENDPOINT`, `MINIO_PUBLIC_URL`, `MINIO_PUBLIC_ENDPOINT` | Object store addresses |
| `METRICS_DATABASE_URL`, `UPLOAD_RETENTION_DAYS`, `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES`, `AUTH_REFRESH_TOKEN_EXPIRE_DAYS`, `ENVIRONMENT` | Data and session settings (defaults in `.env`) |
| `WAF_MODE` | Web application firewall mode (section 5) |
| `BACKUP_INTERVAL_HOURS`, `BACKUP_RETENTION_DAYS`, `FAILOVER_AFTER_SECONDS` | Backups and failover (section 6) |

Optional integrations, off when left empty: SMTP for scheduled report e-mail (`SMTP_*`), Twilio for SMS and WhatsApp alerts (`SMS_PROVIDER=twilio`, `TWILIO_*`), Zoho CRM sync (`ZOHO_CLIENT_ID`, `ZOHO_CLIENT_SECRET`, `ZOHO_REFRESH_TOKEN` and the other `ZOHO_CRM_*` values), Zoho Mail (`ZOHO_ACCESS_TOKEN`, `ZOHO_MAIL_ACCOUNT_ID`, and a real verified `ZOHO_MAIL_FROM_ADDRESS`), and Microsoft SSO (`AUTH_MICROSOFT_*`).

### 4.2 Secrets that must be rotated before go-live

These were stored in plaintext files and are still in git history, so they count as exposed even after this branch is merged:

1. `AUTH_MICROSOFT_CLIENT_SECRET`: create a new client secret in Azure (App registrations, Certificates and secrets) and delete the old one.
2. `ZOHO_ACCESS_TOKEN`: revoke and reissue in the Zoho API console.
3. `JWT_SECRET_KEY`: a new random value. This signs every user out.
4. `POSTGRES_PASSWORD`: change it in the database first (`ALTER ROLE baseline_admin PASSWORD '...'`), then in `.env`. This includes the password that was hard-coded in `services/auth-service/alembic.ini`.
5. `MINIO_ROOT_PASSWORD`, `WEBHOOK_SECRET` and `GRAFANA_ADMIN_PASSWORD`.

Rewriting git history to remove the old values is optional. Rotation is not.

### 4.3 Email: alerts through the Zoho Mail API, reports through SMTP

The two kinds of email take different routes.

**Alert emails** (alert-service) are sent through the Zoho Mail REST API. If the API is not configured, or a send through it fails, alert-service falls back to SMTP with the values below, so alerts still go out.

| Variable | Value |
|---|---|
| `ZOHO_MAIL_ACCOUNT_ID` | the account id of the sending mailbox (Zoho Mail, Settings, Mail Accounts, or `GET /api/accounts`) |
| `ZOHO_MAIL_FROM_ADDRESS` | that mailbox or a verified alias. Zoho rejects any other sender |
| `ZOHO_MAIL_API_URL` | `https://mail.zoho.eu/api` for EU accounts (default `https://mail.zoho.com/api`) |
| `ZOHO_ACCOUNTS_URL` | `https://accounts.zoho.eu` for EU accounts (default `https://accounts.zoho.com`) |
| `ZOHO_CLIENT_ID`, `ZOHO_CLIENT_SECRET`, `ZOHO_REFRESH_TOKEN` | a Zoho OAuth self client and its refresh token (recommended) |
| `ZOHO_ACCESS_TOKEN` | only if you cannot use a refresh token. Zoho access tokens expire after one hour, so alerts stop until it is replaced |

With the refresh token set, the services get a new access token from `ZOHO_ACCOUNTS_URL` when they need one and keep it until shortly before it expires, so nothing has to be renewed by hand. Create the refresh token once in the Zoho API console (Self Client, Generate Code) with the scopes `ZohoMail.messages.CREATE` and, if CRM sync is used, `ZohoCRM.modules.READ`. One refresh token can carry both scopes, and the same three variables then serve alert email, WhatsApp through Zoho and CRM sync.

**Scheduled report emails** (report-service and its Celery worker) go out over SMTP. With Zoho Mail on the EU data centre set:

| Variable | Value |
|---|---|
| `SMTP_HOST` | `smtp.zoho.eu` (`smtp.zoho.com` for accounts on zoho.com) |
| `SMTP_PORT` / `SMTP_STARTTLS` / `SMTP_SSL` | `587` / `true` / `false`, or `465` / `false` / `true` |
| `SMTP_USERNAME` | the full mailbox address |
| `SMTP_PASSWORD` | a Zoho app password (My Account, Security, App Passwords), never the account password |
| `SMTP_FROM` | the same mailbox or one of its aliases, otherwise Zoho rejects the message |

Add SPF and DKIM records for the sending domain in Zoho Mail admin so messages are not marked as spam. Restart the services after changing these values (`docker compose up -d alert-service report-service celery-worker`). Settings, Integrations shows which of these are configured, without showing any secret.

Only the services that call outside services join the `baseline-egress` network: alert-service (Zoho Mail, Twilio, Zoho WhatsApp), report-service and celery-worker (SMTP), core-service (Zoho CRM sync), auth-service (Microsoft sign-in, SIEM) and certbot. Everything else is on the internal network only.

### 4.4 SIEM export

The audit trail can be streamed to a security monitoring system (`SIEM_*` in `.env`). It is off unless `SIEM_ENABLED=true`. Syslog defaults to TLS on port 6514 (`SIEM_SYSLOG_PROTOCOL=tls`, `SIEM_SYSLOG_PORT=6514`). Plain `tcp` or `udp` on port 514 is accepted for collectors on a trusted network only, because the events then cross the network unencrypted. Set `SIEM_SYSLOG_CA_FILE` if the collector uses a private CA.

### 4.5 Upload size limit

`MAX_UPLOAD_SIZE_MB` (default 500) is the one limit for uploads. nginx, Kong and upload-service all read it, so a file is either accepted everywhere or refused with 413 at the edge. Change it in `.env` and run `docker compose up -d nginx kong upload-service`.

### 4.6 Who can read the audit log

Read access follows least privilege, and the API and the screens apply the same rule:

| Role | Audit log access |
|---|---|
| Platform administrator | Every entry |
| Auditor with no client | Every entry, read only |
| Auditor assigned to a client | That client's entries only |
| Client administrator | Their own client's entries only |
| Operator, read-only viewer | None (the API answers 403 and the menu item is hidden) |

An export from the Audit Logs screen contains only the entries the user is allowed to read. The rule is in `services/auth-service/app/routers/audit.py` (`AUDIT_READERS` and the scope check below it). Everyone, whatever their role, can see their own sign-in history under Settings, Security.

### 4.7 Platform security settings

Settings, Security holds the platform-wide rules. Only a platform administrator can change them; everyone else sees them read only.

- **Password policy**: minimum length (12 by default), required character types and an optional expiry. It is enforced when a user sets or changes a password, when an administrator creates a user, and when a temporary password is generated. A new password can never be the same as the current one.
- **Session timeout**: a session with no activity for this long must sign in again (4 hours, 240 minutes, by default). The browser signs out after this long without activity, the refresh token expires with it, and access tokens never outlive it. Lowering it also ends existing sessions older than the new limit at their next refresh. Deactivating, erasing or deleting a user ends that user's sessions at once on every service.
- **API keys**: on or off, how many keys each user may hold and their longest lifetime. Each user manages their own keys on the same screen. A key is shown once and stored only as a SHA-256 hash. Exchange it for a short-lived access token with `POST /api/v1/auth/api-keys/token` and the `X-API-Key` header.
- **Data retention**: audit entries (at least 365 days, or 0 to keep them forever), health metrics and scores, generated reports, and erasure of deactivated accounts. These are applied by a daily clean-up in auth-service, analytics-service and the report Celery beat; Apply now runs the auth part at once. Uploaded files are expired by the MinIO lifecycle rule (`UPLOAD_RETENTION_DAYS`), which is set at deploy time.

When an administrator resets a user's password, the user is signed out everywhere and must choose a new password at the next sign-in. An administrator can also reset another user's MFA, which removes their authenticator and signs them out; they enrol again at the next sign-in. Nobody can reset their own password or MFA this way.

### 4.8 Client data retention

Deactivating a client (Client detail, Deactivate client, Platform Admin only) blocks its users and API keys at once, revokes its collection tokens, pauses its alerts, notifications, scheduled reports and uploads, and hides it from dashboards and lists. A Platform Admin can restore it for 60 days. After that, the `purge_deactivated_clients_daily` Celery beat task (03:30 UTC, in the existing `celery-beat` and `celery-worker` containers) deletes all of the client's rows in both databases and its files in MinIO, keeps the audit log, and writes a `client_purged` audit event. The period comes from `CLIENT_RETENTION_DAYS` (60 when unset). See `docs/CLIENT-DATA-RETENTION.md` for what is deleted and what is kept.

## 5. Web application firewall

nginx runs ModSecurity with the OWASP Core Rule Set 4.25 LTS. `WAF_MODE` controls it:

- `On` (default): requests that match the rules are blocked with 403.
- `DetectionOnly`: matches are logged but nothing is blocked. Use this for the first days on a new install if you want to check for false positives first.
- `Off`: the firewall is disabled. Use this only to rule the firewall out while troubleshooting.

Change the value in `.env` and run `docker compose up -d nginx`. Blocked and detected requests appear in `docker compose logs nginx` and in Kibana (`baseline-logs`). Uploads up to `MAX_UPLOAD_SIZE_MB` (500 MB by default, section 4.5) pass the request body limit on the upload routes.

## 6. Backups, restore and failover

### 6.1 What runs automatically

- **Continuous WAL archiving.** Every database change is archived as it happens, so the recovery point (RPO) is well within the 15-minute target.
- **Base and logical backups** (`pg-backup`) every `BACKUP_INTERVAL_HOURS`: a physical `pg_basebackup` plus a `pg_dump` of each database and the role globals, kept for `BACKUP_RETENTION_DAYS` (default 7, at least `BACKUP_KEEP_MIN` = 2 kept). Archived WAL older than the oldest kept base backup is cleaned up. Expired backups are pruned when the job starts and before and after each run, and a new backup is skipped (logged as `BACKUP SKIPPED`) while less than `BACKUP_MIN_FREE_PCT` (default 15) percent of the disk is free.
- **Object store mirror** (`minio-backup`): all MinIO buckets are mirrored into the `backups` volume on the same schedule. The mirror never deletes, so an object removed by mistake can be recovered.
- **Hot standby** (`timescaledb-replica`) streams from the primary.
- **Automatic failover** (`pg-failover`): if the primary is unreachable for `FAILOVER_AFTER_SECONDS` and the standby is healthy, it fences the old primary and promotes the standby. The services list both database hosts and reconnect to whichever one accepts writes.

### 6.2 Copy backups off the server

The `backups` volume is on the same disk as the database, so it does not protect against losing the server. Copy it offsite at least daily, for example with a cron job that runs `restic` or `rclone` against the volume's path (`docker volume inspect <project>_backups`). Without an offsite copy the RTO and RPO targets do not hold for a full server loss.

### 6.3 Commands

| Task | Command |
|---|---|
| Take a backup now | `make backup` |
| Restore the newest backup and replay all WAL | `make restore` |
| Restore to a point in time | `make restore BACKUP=<name> TARGET="2026-10-13 20:55:00+00"` |
| Return to the normal layout after a failover | `make failback` |

`make restore` stops the application, replaces the database and asks you to type `RESTORE` first. It is destructive for the current data, so take a backup first if the current database is still readable. Backup names are listed by `docker compose run --rm --no-deps --entrypoint ls pg-backup /backups`.

After an automatic failover the system keeps working on the standby, with no standby of its own. Run `make failback` at a quiet time; it needs a few minutes of downtime. Until then, a second failure would cause an outage.

### 6.4 Test the procedures

`make e2e-ha` exercises backup, point-in-time restore, failover, fencing and failback. It is destructive, so run it only against a throwaway stack: `make e2e-ha BASELINE_COMPOSE="docker compose -p baseline-e2e --env-file .env.e2e"` (create `.env.e2e` with `scripts/gen-test-env.py`). Rehearse a restore on a copy of production at least once a quarter.

### 6.5 Limits of this setup

By default both database nodes run on the same server. Failover then covers a crashed or corrupted primary database container, not the loss of the server itself. Surviving a server loss needs the standby on a second host (section 6.6) and the offsite backups in section 6.2.

### 6.6 Deployment step: put the standby on a second server

Do this for any client that needs the service to survive the loss of a whole server. It depends on the client's hosting, so it is a deployment step rather than part of the default stack.

1. **Provision a second server** in a different availability zone or data centre, with the same Docker version, and a private network link to the first (VPC peering, WireGuard or the provider's private network). Do not expose PostgreSQL on a public address.
2. **Open port 5432 between the two servers only**, in both directions, so the standby can stream and so the services can reach whichever node is primary. Require TLS for replication (`hostssl` lines in `pg_hba.conf` for the replication user, limited to the peer's private address).
3. **Run only the database standby on server B**: `timescaledb-replica` with the same `.env` database passwords, pointed at server A's private address as its primary. Seed it with `pg_basebackup` from server A, as the bundled replica does on first start.
4. **List both hosts in the services' database URLs**, for example `postgresql://...@10.0.0.11:5432,10.0.0.12:5432/baseline?target_session_attrs=read-write`. The services already reconnect to whichever host accepts writes.
5. **Run the failover watchdog on a third vantage point**, or on server B, never only on server A. A watchdog that dies with the primary cannot promote the standby. With only two servers there is a risk of split brain during a network partition; the watchdog fences the old primary before promoting, but the safest setup is a small third machine that runs the watchdog and can reach both.
6. **Keep the application stateless and repeatable on server B**: copy the `.env`, the TLS certificate and the compose files, so that if server A is lost you can start the full stack on server B with `make up` after failover, and repoint DNS or a floating IP at it. A floating IP or a load balancer in front of both servers makes this a one-step switch.
7. **Rehearse it**: stop server A completely (not just the container), confirm the standby is promoted within `FAILOVER_AFTER_SECONDS`, bring the stack up on B, and run `make failback` once A is rebuilt. Record the measured RTO.

## 7. Zero-downtime deploys

`make deploy` (or `scripts/rolling-deploy.sh [service ...]`) updates the application services without dropping requests:

1. It builds the new images and runs every `*-migrate` job first.
2. For each HTTP service it starts a surge copy on the new image with the same network aliases, waits until it is healthy, recreates the real container, waits again, then removes the surge copy. Kong re-resolves service names every 10 seconds and balances across both copies in the meantime (`DNS_SETTLE`, default 15 seconds).
3. Celery workers are recreated in place. They only pull jobs from Redis, and unacknowledged jobs are redelivered.

Rules for releases deployed this way:

- **Migrations must be backward compatible** with the code that is still running. Use expand, deploy, contract: add columns or tables in one release, switch the code over, and remove the old ones in a later release.
- Gateway, nginx and database changes are not rolled; schedule those at a quiet time with `make up`.
- To deploy against another stack, set `BASELINE_COMPOSE`, for example `BASELINE_COMPOSE="docker compose -p baseline-e2e --env-file .env.e2e" make deploy`.

The k6 `deploy` profile (`tests/load/api.js`, results in `docs/benchmarks/k6-deploy-summary.json`) ran 30 users through a full rolling deploy: 1,670 requests, 0 failed.

## 8. Known limitations and accepted risks

- **Metrics tenant isolation.** The `baseline_metrics` database now enforces FORCE row-level security through `metric_asset_tenants`. The continuous aggregate `metrics_hourly` cannot carry RLS, so it is closed to the application role and read only through tenant-filtered service code.
- **Filebeat runs as root (audit L-7, accepted).** It needs root to read other containers' log files under `/var/lib/docker/containers` and the Docker socket, which is mounted read-only. Read-only access to the socket is still effectively root on the host. The risk is accepted because Filebeat runs only on the internal network, has no published ports, and uses a dedicated Elasticsearch user that can only write logs. To remove the risk, ship logs with the Docker `json-file` or `journald` driver and a non-root shipper instead. MinIO and certbot also run as root inside their containers.
- **Access token in memory and browser storage.** The refresh token is an httpOnly, Secure, SameSite=Strict cookie scoped to `/api/v1/auth`. The short-lived access token is still readable by page scripts, protected by a strict CSP.

## 9. Updating the stack

Always free disk afterwards with `make clean-disk` (build cache and dangling images; never volumes): neither is cleaned on its own and they have filled the server before.

### 9.1 Normal application update (zero downtime)

Use this when only the Python services, Celery or the frontend application code changed (not nginx, Kong, the database image or branding/static assets served by nginx).

```
make backup
git pull
# add any new variables from the release notes / section 4.1 to .env
make deploy
make clean-disk
make status
```

`make deploy` runs every `*-migrate` job, then rolls the application services (section 7). Sign in and check the dashboard afterwards.

### 9.2 Full rebuild (nginx, gateway, database, frontend or branding)

Use this when nginx, Kong, TimescaleDB, certbot, Elasticsearch or the frontend/branding assets changed (including a logo or favicon update). Rolling deploy does not rebuild those images.

```
make backup
git pull
# add any new variables from the release notes / section 4.1 to .env
make build && make up
make clean-disk
make status
```

### 9.3 Clean reset (DESTROYS ALL DATA)

Only for a throwaway stack or a deliberate wipe before go-live. `docker compose down -v` deletes every project volume: databases, MinIO files, Elasticsearch, Grafana, certificates and backups on this host.

Rotate every stack-owned secret in `.env` **before** the first `make up` of a clean stack. Database, MinIO, Grafana and Elasticsearch store their passwords in the data volumes when they are first created, so a later change in `.env` alone will not match.

```
unset POSTGRES_PASSWORD REDIS_PASSWORD ELASTIC_PASSWORD
# (docker compose prefers shell variables over .env; clear any leftovers from set -a)
docker compose down -v --remove-orphans
# edit .env: fresh hex secrets (section 4), keep Zoho / Microsoft / SMTP / Twilio values
make build && make up
make clean-disk
make status
```

Generate secrets with `openssl rand -hex 32` only. Never put `$` in a value. Never rotate Zoho, Microsoft SSO, SMTP or Twilio values here; those come from the provider.

### 9.4 Secrets that must change together

| Secret | Also update these lines to the same value |
|---|---|
| `POSTGRES_PASSWORD` (`baseline_admin`) | `DATABASE_URL`, `AUTH_DATABASE_URL`, `METRICS_DATABASE_URL` (the password after `baseline_admin:`) |
| `REDIS_PASSWORD` | `REDIS_URL`, `SESSION_REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` (the value after `redis://:`) |

`APP_DB_PASSWORD`, `REPLICATION_PASSWORD`, `JWT_SECRET_KEY`, `MFA_ENCRYPTION_KEY`, `INTERNAL_SERVICE_TOKEN`, `MINIO_ROOT_PASSWORD`, `ELASTIC_PASSWORD`, `KIBANA_PASSWORD`, `FILEBEAT_PASSWORD`, `GRAFANA_ES_PASSWORD`, `GRAFANA_ADMIN_PASSWORD` and `WEBHOOK_SECRET` each stand alone (see the comments above each secret in `.env`). On a running stack, changing a password that lives in a volume also needs the matching change inside that service (or a clean reset, section 9.3).

## 10. Live monitoring at more than one replica

TimescaleDB stays a primary with a hot standby (section 6). The application services are stateless. Scale them independently:

| Service | What to scale | Why |
|---|---|---|
| upload-service | 2 or more | Agent ingest, including compressed live batches |
| analytics-service | 2 or more | Live queries, rollups refresh is in the database, not in the process |
| alert-service | 2 | Metric evaluation and escalation. Both loops are safe to run on every replica: a firing rule dedupes on the open state row |
| report-service, celery-worker | 1 or more | Report generation |

Put the replicas behind the existing nginx and Kong. Do not give each replica its own database URL. `target_session_attrs=read-write` already follows the primary.

The Helm chart in `deploy/helm/baseline` sets the same split: upload defaults to 3 replicas, analytics and alert to 2. Point `secrets.existingSecret` at a Secret copied from the server `.env`. The chart does not replace the TimescaleDB primary and standby; keep that on the compose stack or an equivalent operator and set `database.host`.

Generic OIDC (`OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `OIDC_REDIRECT_URI`) and SAML (`SAML_IDP_SSO_URL`, `SAML_IDP_CERT`, `SAML_SP_ENTITY_ID`, `SAML_ACS_URL`) are off until those values are set. SAML uses the POST binding and checks an RSA-SHA256 signature with the IdP certificate. Microsoft sign-in is unchanged.
