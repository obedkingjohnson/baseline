# Baseline

Baseline is a self-hosted, white-label server health check platform. An IT support firm runs it in Docker on their own servers and sets the name, logo, colours, report templates and health grades from the interface. It collects diagnostic output, scores health, raises alerts and produces a client-ready report.

This repository holds the whole platform: six FastAPI services (auth, core, analytics, upload, alert, report) plus shared code, the React frontend, and the Docker Compose stack (nginx with ModSecurity, Kong, TimescaleDB primary and standby, Redis, MinIO, Prometheus, Grafana, Elasticsearch, Kibana, Filebeat).

Organisation customisation is described in [docs/customisation.md](docs/customisation.md). Adding a capture parser is described in [docs/parsers.md](docs/parsers.md). A synthetic AIX capture is in [samples/aix-lab-01.txt](samples/aix-lab-01.txt).

For a production install, TLS, secrets, backups and failover, read [DEPLOYMENT.md](DEPLOYMENT.md). Server sizing is in [docs/SERVER-REQUIREMENTS.md](docs/SERVER-REQUIREMENTS.md). [AUDIT.md](AUDIT.md) records what was reviewed, what was fixed and the known limits.

## What it does

- **Uploads and analysis.** Operators upload the `.tar.gz` bundle produced by the collection scripts. Uploads are validated, stored in MinIO, parsed and turned into metrics and findings. The limit is one value, `MAX_UPLOAD_SIZE_MB` (500 MB by default), applied by nginx, Kong and upload-service.
- **Health analytics.** Metrics are kept in TimescaleDB. Each asset gets category scores, baselines and deviations.
- **Alerts.** Threshold policies raise alerts and notify by email, SMS and WhatsApp, with escalation. Maintenance windows pause alerts during planned work, on-call rotations decide who is paged, and related open alerts are grouped by asset and category.
- **Reports.** Report templates and a builder produce PDF reports, with data exports in Excel, CSV and JSON, and scheduled delivery by email.
- **Clients and assets.** Each client is a tenant. PostgreSQL row-level security keeps every client's data separate, and the services connect as a role that cannot bypass it. Client WhatsApp numbers can be pulled from Zoho CRM.
- **Users and access.** Five built-in roles (platform administrator, client administrator, operator, read-only viewer, auditor), custom roles that narrow them, TOTP MFA, Microsoft sign-in, a configurable password policy and session timeout, and personal API keys.
- **Privacy and audit.** Every change is written to an audit log, which can be streamed to a SIEM. Users can download their own data, administrators can export or erase a user's personal data, and retention periods are set in the application and applied daily.

## Architecture

```
 browser ──HTTPS──> nginx (TLS, ModSecurity WAF, frontend) ──> Kong (JWT, rate limits, routing)
                                                                 │
     ┌──────────────┬───────────────┬────────────────┬───────────┴────┬────────────────┐
 auth-service   core-service   analytics-service  upload-service  alert-service  report-service
 users, MFA,    clients,       metrics, scores,   uploads,      policies,      PDF, exports,
 roles, audit,  assets,        baselines,         parsing         notifications, schedules
 security       settings, CRM  retention                          operations     (Celery worker + beat)
     └──────────────┴───────────────┴────────────────┴────────────────┴────────────────┘
            TimescaleDB primary + hot standby, Redis, MinIO, Prometheus, Grafana, Elasticsearch, Kibana
```

Three Docker networks keep the parts apart:

| Network | Members |
|---|---|
| `baseline-public` | nginx only. Ports 80 and 443 are the only public ports |
| `baseline-egress` | the containers that must reach the internet: auth-service (Microsoft sign-in, SIEM), core-service (Zoho CRM), alert-service (Zoho Mail API, Twilio), report-service and celery-worker (SMTP), certbot |
| `baseline-internal` | everything, with no route out |

The database runs as a primary with a streaming standby, continuous WAL archiving, scheduled backups and automatic failover (DEPLOYMENT.md section 6).

## Quick start (local)

Requirements: Docker 24 or later with the Compose v2 plugin, and about 16 GB of RAM for the full stack.

```bash
# copy the prepared .env onto the server (it is not in git), then: chmod 600 .env
# Fill secrets with: openssl rand -hex 32   (never base64, never "$" in a value)
# See DEPLOYMENT.md section 9 for update vs full rebuild vs clean reset.
make build
make up
make status        # one-off jobs exit 0, everything else reports healthy
```

Open `https://localhost` (a self-signed certificate until a real one is issued) and sign in with `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD`. There are no default credentials. The first sign-in asks for a new password and MFA enrolment; remove the two `BOOTSTRAP_ADMIN_*` lines from `.env` afterwards.

Optional integrations stay off until configured: Zoho Mail API for alert email, SMTP for report email, Twilio for SMS and WhatsApp, Zoho CRM, Microsoft Entra ID and SIEM export. DEPLOYMENT.md section 4 lists the variables; Settings, Integrations shows which are configured, without showing secrets.

## Local ports

Only nginx is published on all interfaces. These are bound to `127.0.0.1` for administration:

| Port | Service |
|---|---|
| 5432 | TimescaleDB |
| 3000 | Grafana |
| 9090 | Prometheus |
| 9200 | Elasticsearch |
| 5601 | Kibana |
| 9001 | MinIO console |

## Commands

| Command | What it does |
|---|---|
| `make up` / `make down` | Start or stop the stack |
| `make build` | Build every image |
| `make build-app` / `make up-app` | Build or start only the six API services |
| `make report-runtime` | Rebuild and restart report-service, the Celery worker and beat |
| `make frontend-build` | Build the frontend with Vite |
| `make status` / `make logs` | Container status, or follow the logs |
| `make test` | Every backend suite with the 80% coverage gate, then the frontend tests |
| `make e2e` | Smoke test against a running stack (use a throwaway stack, see below) |
| `make e2e-ha` | Backup, restore, failover and failback test (destructive, throwaway stack only) |
| `make deploy` | Zero-downtime rolling update of the application services (then `docker builder prune -af`) |
| `make build && make up` | Full rebuild when nginx, Kong, the database or frontend/branding changed (then prune) |
| `make backup` / `make restore` / `make failback` | Database backup, restore and return after failover |
| `make lock` | Regenerate the pinned `requirements.lock` files |

## Tests

`make test` starts throwaway PostgreSQL (TimescaleDB) and Redis containers, runs the shared tests and every service's tests as the non-owner database role under row-level security, fails any service below 80% coverage, then runs the frontend tests and removes the containers. Report-service needs the WeasyPrint system libraries, so on macOS run its tests inside the report-service image.

CI (`.github/workflows/ci.yml`) runs the same suites on every push: lint, each service in its own job with the 80% gate, the frontend type check, lint and tests with the coverage floor in `frontend/vitest.config.ts`, and a Compose config check.

End-to-end tests run against a separate stack so they never touch real data:

```bash
python3 scripts/gen-test-env.py          # writes .env.e2e with random test secrets
docker compose -p baseline-e2e --env-file .env.e2e up -d --build
make e2e ENV_FILE=.env.e2e
docker compose -p baseline-e2e --env-file .env.e2e down -v
```

## Repository layout

```
services/             auth, core, analytics, upload, alert and report services, plus shared code
frontend/             React and TypeScript single-page app, built with Vite
nginx/  kong/         edge proxy with WAF, and the API gateway template
timescaledb/          database init scripts, RLS helpers, retention policies
minio/  redis/        object storage and cache configuration
prometheus/ grafana/  metrics and dashboards
elasticsearch/ kibana/ filebeat/   log collection
ops/  scripts/        backup, restore, failover, rolling deploy and test helpers
tests/                end-to-end and load tests
docs/                 server requirements and benchmarks
```

## Automatic collection

Uploads stay available for every client and asset. Automatic collection is off until you turn it on.

In Settings, Automatic collection, each client has one default:

- **Off.** Nothing is installed. Operators keep downloading the script from Scripts, running it, and uploading the zip.
- **Scheduled collector.** The same script package runs on a timer and posts the report.
- **Always-on agent.** A small Python program stays running and posts a short sample on an interval (60 seconds unless you change it). A full grade still runs about once an hour.

Each asset can inherit that default, turn automation off, or pick the other mode. An asset set to Off rejects automated ingestion even when the enrolment token is valid. A manual upload is still accepted.

Generate an enrolment token in that Settings section. It is shown once, inside the install command, and only its hash is stored. Revoking or generating a new token stops the old one. The first run on a server exchanges the token for an asset credential.

Linux scheduled install is a systemd timer. Linux always-on install is a systemd service. Windows uses a Task Scheduler task that runs at startup as SYSTEM (a Python script cannot register as a Service Control Manager service without a second binary). Uninstall commands are next to the install commands.

The host needs Python 3 and HTTPS to this server. The scheduled job also needs a script package on the Scripts page for that client. The package should write its JSON or zip into the directory named by `BASELINE_OUTPUT_DIR`, or print JSON to stdout.

Live monitoring is a separate switch in that same Settings section, off until you turn it on for a client or an asset. When it is on, the always-on agent also streams CPU, memory, swap, disk, filesystem, network, load, top processes and uptime. The default interval is 15 seconds and the minimum is 5. Samples are gzipped, sent with the per-asset credential, and kept on disk while the network is down. The same Python file runs on Linux, AIX, VIOS and Windows. Open Fleet for the current status of every asset, or the Live tab on an asset for charts. Metric rules and alert history are under Alerts.

Raw samples are kept for 14 days, 5-minute rollups for 90 days, and 1-hour rollups for 13 months. Change those with `LIVE_RAW_RETENTION_DAYS`, `LIVE_ROLLUP_5M_RETENTION_DAYS` and `LIVE_ROLLUP_1H_RETENTION_DAYS`, or from the retention API. `METRIC_EVAL_SECONDS` is how often rules are checked (30 when unset).

Integrations adds discovery (a scan of at most 32 addresses, or a report from an agent, then approve to create the asset), built-in checks, log search, Prometheus remote write, OTLP JSON metrics, and a Prometheus query API at `/api/v1/prom/api/v1/query`. Remote write and OTLP need `REMOTE_WRITE_TOKEN` and an `X-Asset-Id` header. vCenter, AWS and Azure checks stay off until `VMWARE_USER`, `VMWARE_PASSWORD`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` and `AZURE_CLIENT_SECRET` are set. Dashboards are under Dashboards, with Fleet, Linux, Windows and AIX/VIOS templates.

Copy the commands from Settings rather than inventing them. They point at this server's public HTTPS address.

## Security notes

- Secrets live only in the server `.env` (git-ignored, `chmod 600`). Services refuse to start outside development when a secret is missing, short or a placeholder.
- Kong's admin API listens on localhost inside its container and is never published.
- The content security policy allows no third-party scripts or images. The MFA QR code is generated in the browser, so the enrolment secret never leaves the page.
- Passwords follow the policy in Settings, Security. API keys are stored only as hashes. An administrator password reset signs the user out everywhere and forces a new password at the next sign-in.
- Audit log read access is least privilege and documented in DEPLOYMENT.md section 4.6.
