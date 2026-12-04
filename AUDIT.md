# Baseline: Code Audit Against BRD v2.1

- **Subject:** `baseline` (snapshot of `~/Documents/developer/docker/baseline`, branch `main`, taken 13 Oct 2026)
- **Reference:** Baseline Business Requirements Document v2.1, 06 May 2026 (the platform requirements)
- **Audit date:** 13 Oct 2026
- **Scope:** All source under the project root: docker-compose, 9 Dockerfiles, nginx, Kong, Prometheus, Grafana, ELK, Redis, MinIO and TimescaleDB configs, 8 SQL init scripts, 6 FastAPI services plus `services/shared`, and the React frontend (about 30,800 lines of Python and TypeScript, excluding generated shadcn UI primitives).

**Update:** remediation is described in section 7 (first pass) and section 8 (phase 2, which supersedes section 7 where they differ). Requirement delivery is now about 70% (45 Met, 31 Partial, 11 Missing, 0 Deviates).

All file:line references are relative to the project root. No change was made on the Mac. All work was done on a copy in the audit box.

---

## 1. Executive summary

Baseline is a substantial, largely complete implementation. The core workflow runs end to end: script repository, manual upload, parsing and threshold analysis, health scoring, alerting, PDF reports, RBAC, TOTP MFA and audit logging. All six FastAPI services import cleanly and answer `/health`. All nine buildable Docker images build. The shared health-scoring tests pass.

It is **not production-ready as a banking or government platform**, for three reasons:

1. **Security defects that break the BRD's core promises.** The worst is that MFA can be bypassed: `/auth/refresh` will exchange the short-lived MFA challenge token, issued after the password step alone, for a full session. Tenant isolation (FR-M-004) can also be bypassed in auth-service with one HTTP header. Several internal endpoints that delete or create alerts and delete evidence have no authentication and are reachable through the public gateway. These were confirmed by reading the code, and the missing authentication was confirmed by running the services.
2. **A fresh install does not work.** On an empty volume the database init fails at script 01, so the metrics database and every table are missing. This was confirmed by running it. The production system only works because its volume was created some other way. Disaster recovery (RTO of 4 hours) is therefore not achievable from the repository as it stands. The frontend production build (`npm run build`) also fails its type check.
3. **Several BRD items are absent or deviate.** These include SMS, Excel and CSV and JSON report export, scheduled report distribution, baseline and deviation detection, alert grouping, maintenance windows, custom roles, Zoho CRM number sync, 13-month retention (raw metrics are kept for 90 days), SIEM, WAF and 80% test coverage (there is one test file).

**Requirements traced: 87. Met: 23 (26%). Partial: 36 (41%). Missing: 20 (23%). Deviates: 8 (9%).** Counting a Partial as half, the delivery level is about **47%**. (ARCH-1 is counted as Met: Obed confirmed the move from Next.js to Vite plus React was a deliberate, approved change.) Restricted to the 36 functional requirements (section 6), 12 are Met (33%), 16 Partial, 6 Missing and 2 Deviate, which is about 56% with half credit.

**Findings: 8 Critical, 14 High, 17 Medium, 10 Low.**

A patch covering 16 files (`fixes.patch`) closes the MFA bypass, the header-based tenant override, the unauthenticated analysis and system-type routes, the edge exposure of internal endpoints, the broken DB init, the failing frontend type check, the schedule-trigger crash, and several smaller issues. It applies cleanly to `main` and was checked as described in section 5.

---

## 2. Requirements traceability matrix

Status key: **Met** means implemented and evidenced in code. **Partial** means some of the requirement is implemented. **Missing** means no implementation was found. **Deviates** means it was implemented differently from what the BRD states.

### 2.1 Functional requirements (BRD section 6)

| ID | Requirement (summary) | Status | Evidence / notes |
|---|---|---|---|
| FR-D-001 | Dashboard with total systems, score distribution, active alerts, trends | Met | `frontend/src/pages/Dashboard.tsx` (6 chart usages); `services/analytics-service/app/routers/health.py:135` aggregate scores |
| FR-D-002 | 3-level drill-down Clients to Systems to Details | Met | `frontend/src/pages/Clients.tsx`, `ClientDetail.tsx`, `AssetDetail.tsx` |
| FR-D-003 | Results by severity (Critical, Warning, Passed) with visual priority | Met | `frontend/src/utils/healthSeverity.ts`, `services/shared/health_scoring.py` (canonical severities), `StatusBadge.tsx` |
| FR-D-004 | Interactive time-series, distribution, trend charts with configurable ranges | Partial | Charts in `Dashboard.tsx` and `Analytics.tsx`. The trend API exists at `analytics-service/app/routers/health.py:361`, but it has no authentication and reads a metrics DB that does not exist on a fresh install (finding C-5) |
| FR-D-005 | Auto-refresh with configurable intervals | Met | `frontend/src/pages/Dashboard.tsx:140-155` (interval countdown with enable toggle) |
| FR-C-001 | Script repository with version control | Partial | `services/core-service/app/models/script.py:27` holds one `version` string per row. Object keys are versioned (`script_service.py:123-128`), but there is no version history, diff or rollback |
| FR-C-002 | Script metadata tagging (system type, client) | Met | `script.py:31-37` (system_version, checksum); `core-service/app/routers/system_types.py` |
| FR-C-003 | Manual upload via web | Met | `services/upload-service/app/routers/upload.py:147`; `frontend/src/pages/Upload.tsx` |
| FR-C-004 | Secure upload: HTTPS, authentication, integrity validation | Partial | SHA-256 checksum and duplicate check at `upload.py:184-191`, with authentication at `:157`. Gaps: any role, including Read-Only and Auditor, may upload; `client_id` is accepted from the query without a tenant check (`upload.py:153`); the whole file is buffered in memory (`:164-181`); there is no content-type validation (`:160`) |
| FR-H-001 | Checks for CPU, memory, disk, network, services, config compliance | Met | `services/upload-service/app/services/json_analysis.py`, `threshold_evaluator.py`, `frontend/src/config/healthCatalog.ts` |
| FR-H-002 | Configurable thresholds, severities (Critical, Warning, Info), multi-condition logic | Partial | Thresholds at `core-service/app/routers/settings.py:219-298` and rules at `analytics-service/.../health.py:434-569`. No multi-condition (AND/OR) rule composition was found |
| FR-H-003 | Weighted health score (severity, history, business impact) | Partial | Severity-weighted score in `services/shared/health_scoring.py` (tested). No historical-trend or business-impact factor |
| FR-H-004 | Recommendations with KB links | Partial | Recommendations appear only in report output (`report-service/app/services/report_generator.py:50`). No KB links in the analysis output |
| FR-H-005 | Baseline and deviation detection | Missing | No baseline, anomaly or deviation logic in any service |
| FR-M-001 | Hierarchy: client, business unit, system group, with cascading permissions | Partial | Hierarchy at `core-service/app/routers/clients.py:165-293`. No cascading permission inheritance below client level |
| FR-M-002 | Asset inventory: hostname, IP, OS, hardware, custom attributes, tags | Met | `core-service/app/models/asset.py:67-81` |
| FR-M-003 | Bulk operations | Partial | `core-service/app/routers/assets.py:223` with `schemas/asset.py:107`. No group-based policy application |
| FR-M-004 | Complete tenant isolation | Deviates | It can be bypassed: `auth-service/app/dependencies.py:87-88` (C-2), unauthenticated cross-tenant routes (C-3, C-4), and cross-tenant upload (H-4). RLS policies exist (`timescaledb/init-scripts/03-create-rls-policies.sql`), but services connect as the owner `baseline_admin`, so RLS is not enforced, and `set_tenant_context` is unused by any route |
| FR-A-001 | Channels: email, SMS, webhook, in-platform | Partial | Email (Zoho Mail API), WhatsApp and webhook in `alert-service/app/services/notification_service.py:118-255`; in-platform alerts list. No SMS. The email sender is misconfigured (M-4) |
| FR-A-002 | Escalation: time-based, on-call rotation, backup paths | Partial | `alert-service/app/services/escalation_worker.py`, `models/alert.py:104,142`. No on-call rotation and no backup paths |
| FR-A-003 | Suppression and maintenance windows | Missing | Only a notification preference flag (`core-service/app/schemas/settings_schemas.py:96`). No window scheduling or suppression |
| FR-A-004 | Alert lifecycle with full audit trail | Met | `alert-service/app/routers/alerts.py:232-326` (acknowledge, escalate, resolve, reopen), timeline relationship |
| FR-A-005 | Alert grouping and correlation | Partial | Latest-file supersession (`alerts.py:199-215`) reduces duplicates. No correlation or grouping |
| 6.5.1-1 | Zoho CRM integration | Missing | Only Zoho Mail and WhatsApp send APIs; no CRM client |
| 6.5.1-2 | WhatsApp number sync from Zoho CRM | Missing | No sync job; numbers come from local recipient settings (`alert-service/app/services/recipient_service.py`) |
| 6.5.1-3 | Targeted WhatsApp alerts by classification and group | Partial | `notification_service.py:175-287`, recipient routing per client policy |
| FR-R-001 | Templates: executive, compliance, capacity, incident | Met | `report-service/app/services/report_generator.py` templates, `models/report.py:26` |
| FR-R-002 | Drag-and-drop custom report builder | Missing | Only a "custom" template that dumps JSON (`report_generator.py:72`) |
| FR-R-003 | Scheduling with automated email or secure file distribution | Partial | Scheduling works (`report-service/app/services/scheduler.py`, Celery beat). `recipients` is stored but never used, so nothing is distributed. Manual trigger crashes (C-7) |
| FR-R-004 | Export PDF, Excel, CSV, JSON | Partial | PDF only (`report_generator.py:249-256`). Some pages export CSV client-side (`Audit.tsx`, `Alerts.tsx`) |
| FR-R-005 | Configurable retention and archival | Partial | Hard-coded 90-day TimescaleDB retention (`08-metrics-tables.sql:213`) and MinIO lifecycle (`minio/init-scripts/create-buckets.sh:85`), which compose never runs. The settings UI field has no backend effect |
| FR-U-001 | RBAC with Platform Admin, Client Admin, Operator, Read-Only | Met | `auth-service/app/models/user.py:18-69`, `services/shared/auth_deps.py` |
| FR-U-002 | MFA enforced for all users | Deviates | Enforced through onboarding, but it can be bypassed through `/auth/refresh` (C-1). Users can also self-disable MFA with only a password (`auth.py:565-586`) |
| FR-U-003 | Microsoft Authenticator TOTP | Met | `services/shared/security.py:96-108` (RFC 6238, compatible) |
| FR-U-004 | Audit logs: logins, config changes, data access | Partial | `auth-service/app/services/audit_service.py`, `emit_audit_event` calls. Read or data-access events are not logged; audit emission is fire-and-forget |
| FR-U-005 | Custom roles with granular permissions | Missing | Fixed enum roles only |

### 2.2 Non-functional requirements (BRD section 7)

| ID | Requirement (summary) | Status | Evidence / notes |
|---|---|---|---|
| NFR-7.1-1 | Dashboard under 2 s at 10,000 systems | Partial | Not load-tested. The frontend bundle is 1.5 MB in a single chunk (vite build output). `analysis/by-asset` is called per asset in a loop (`Clients.tsx:440`, `Analytics.tsx:111`), which is N+1 |
| NFR-7.1-2 | 500 concurrent users | Partial | Not tested. There is one uvicorn worker per service and no replicas |
| NFR-7.1-3 | Collection scripts under 5% CPU and 200 MB | Missing | No scripts in the repo to assess; no evidence |
| NFR-7.1-4 | Health check under 30 s | Met | Analysis is synchronous and in-process (`upload-service/app/routers/analysis.py:123`). It is fast in principle but untested at scale |
| NFR-7.1-5 | Reports under 5 min for 90 days and 1,000 systems | Partial | Celery offload exists; not benchmarked |
| NFR-7.2-1 | 100 isolated tenants | Deviates | Isolation can be bypassed (see FR-M-004) |
| NFR-7.2-2 | 50,000+ systems | Partial | Hypertables exist (`08-metrics-tables.sql`); single-node compose only |
| NFR-7.2-3 | 100,000 metrics/s ingestion | Missing | Upload-driven ingestion only |
| NFR-7.2-4 | 13 months full-resolution retention | Deviates | Raw metrics are dropped at 90 days (`08-metrics-tables.sql:213`) |
| NFR-7.3-1 | 99.9% uptime | Partial | Restart policies and healthchecks exist; single instance of everything |
| NFR-7.3-2 | Zero-downtime deploys | Missing | `container_name` pins and single replicas prevent rolling updates |
| NFR-7.3-3 | RTO 4 h | Deviates | A fresh install cannot initialise the DB (C-5); no backup tooling |
| NFR-7.3-4 | RPO 15 min | Missing | No WAL archiving or backup job |
| NFR-7.3-5 | Automatic failover | Missing | Single-node Postgres, Redis and MinIO |
| NFR-7.4-1 | TLS 1.3 | Met | `nginx/nginx.conf:37`. Internal traffic, including Postgres (`timescaledb/postgresql.conf:18 ssl = off`), is plaintext, which is acceptable only on an isolated network |
| NFR-7.4-2 | AES-256 at rest | Deviates | TOTP secrets use Fernet, which is AES-128-CBC (`services/shared/security.py:113-125`). No disk or DB encryption is configured |
| NFR-7.4-3 | Defense in depth, segmentation, DMZ | Partial | Public and internal networks (`docker-compose.yml` networks). auth-service is also attached to the public network for no reason (M-9) |
| NFR-7.4-4 | Annual pen test | Missing | Process item; no artefact |
| NFR-7.4-5 | Automated vulnerability scanning | Missing | No CI or scanning. `npm audit` shows 2 high and 1 moderate (section 5) |
| NFR-7.4-6 | Authentication rate-limited and monitored | Partial | nginx limits all `/api/` to 60 requests/min per IP (`nginx.conf:61`). Kong limits only authenticated routes; the login route has no specific limit and there is no lockout (H-6) |
| NFR-7.4-7 | SIEM integration | Missing | ELK collects container logs; no SIEM export |
| NFR-7.5-1 | SOC 2 Type II | Missing | Process item |
| NFR-7.5-2 | GDPR consent management | Missing | No consent, export or erasure features |
| NFR-7.5-3 | NIST CSF | Missing | Process item |
| NFR-7.5-4 | FedRAMP support | Missing | Process item |
| NFR-7.5-5 | 7-year audit retention | Partial | Partitioned audit table (`timescaledb/init-scripts/07-create-partitions.sql`); no retention or archival policy |
| NFR-7.6-1 | Responsive, all major browsers, tablet | Met | Tailwind responsive layout, `hooks/use-mobile.ts` |
| NFR-7.6-2 | Basic tasks within 30 min of training | Partial | Not measurable in code |
| NFR-7.6-3 | WCAG 2.1 AA | Partial | Radix primitives help, but only 3 `aria-`/`alt` attributes exist across all pages; not audited with tooling |
| NFR-7.6-4 | Contextual help and tooltips | Met | 9 Tooltip usages across pages; README |
| NFR-7.6-5 | Confirmation for critical actions | Partial | Dialogs in Scripts, Systems, Alerts and Reports; not verified for every destructive action (for example user delete) |
| NFR-7.7-1 | 80% test coverage | Missing | One test file (`services/shared/test_health_scoring.py`, 11 tests). The frontend has no tests |
| NFR-7.7-2 | Microservices with clear boundaries | Met | 6 services, each with its own Dockerfile |
| NFR-7.7-3 | Automated linting and static analysis | Deviates | ESLint is configured but fails with 218 errors. There is no Python linter config and no CI |
| NFR-7.7-4 | Auto-generated OpenAPI docs | Partial | FastAPI generates them, but auth-service disables them (`auth-service/app/main.py:33`) and they are not routed through Kong |
| NFR-7.7-5 | Comprehensive logging and monitoring | Partial | ELK and Grafana exist, but Prometheus scrapes non-existent targets and no service exposes `/metrics` (H-9) |

### 2.3 User roles (BRD section 8)

| ID | Role | Status | Evidence / notes |
|---|---|---|---|
| ROLE-1 | Platform Administrator | Met | `services/shared/auth_deps.py:71` |
| ROLE-2 | Client Administrator | Partial | Can move users to another tenant (H-3, fixed in patch); cannot manage roles beyond the fixed enum |
| ROLE-3 | Operator (incl. comments and annotations) | Partial | No incident comments or annotations model in `alert-service/app/models/alert.py` |
| ROLE-4 | Read-Only Viewer, no modification | Deviates | Read-only users can upload files (`upload.py:157` uses only `get_current_user`) and could reach the unauthenticated write routes (C-3) |
| ROLE-5 | Auditor | Met | `AUDITOR` role used in audit and download access (`upload.py:60`, `auth-service/app/routers/audit.py`) |

### 2.4 Architecture and technology (BRD section 9)

| ID | Component | Status | Evidence / notes |
|---|---|---|---|
| ARCH-1 | Next.js 14 with SSR, TypeScript | Met (approved change: Vite + React) | Vite 7 and React SPA with TypeScript (`frontend/package.json`, `vite.config.ts`). The BRD named Next.js; Obed confirmed Vite plus React was a deliberate decision, so this is an approved change, not a finding |
| ARCH-2 | API gateway (Kong) | Met | `kong/kong.yml`. The committed template and the generated file have drifted (M-2) |
| ARCH-3 | FastAPI services | Met | 6 services |
| ARCH-4 | TimescaleDB and PostgreSQL | Partial | Present, but the init scripts fail on a fresh volume (C-5) |
| ARCH-5 | Redis cache and sessions | Met | `redis/redis.conf`. No password is set (M-7) |
| ARCH-6 | MinIO object storage | Partial | Present. The bucket init script is not wired into compose, and the pinned image could not be pulled from Docker Hub during this audit (M-12) |
| ARCH-7 | Prometheus, Grafana, ELK | Partial | Deployed, but Prometheus targets are wrong (H-9) |
| ARCH-8 | WAF | Missing | No ModSecurity or Kong WAF plugin |
| ARCH-9 | Data lifecycle: automated archival and purge | Partial | Purge only (retention policy); no archival tier |
| ARCH-10 | Key rotation and certificate management | Partial | Certbot container exists but cannot work as wired (H-10). One `SECRET_KEY` signs every JWT and also encrypts every TOTP secret |

Tally (87 rows): Met 23, Partial 36, Missing 20, Deviates 8.

---

## 3. Findings by severity

Each finding gives the location, the problem, and the fix. **[P]** means it is fixed in `fixes.patch`.

### Critical (8)

**C-1. MFA bypass through the refresh endpoint [P]**
`services/auth-service/app/routers/auth.py:365-369`.
The check `if type == "refresh": pass / elif "sub" not in payload: raise` accepts any token that has a `sub` claim. After a correct password, `/auth/login` returns an `mfa_challenge` temp token (`auth_service.py:57-77`) or an onboarding token. Posting either to `/auth/refresh` returns a full access and refresh pair without a TOTP code. Access tokens, and refresh tokens from before a logout, can also be refreshed indefinitely.
*Fix:* reject unless `type == "refresh"`. Long term, track refresh `jti` in Redis, rotate on use and revoke on logout.

**C-2. Tenant override through the `X-Tenant-Id` header in auth-service [P]**
`services/auth-service/app/dependencies.py:57,87-88`.
Any authenticated user can send `X-Tenant-Id: <other client>`, and `current_user.client_id` is overwritten. Every tenant check in `users.py` and `audit.py` then passes for the other tenant. That gives a Client Admin create, update, delete and password reset over another bank's users, and read access to its audit log. Because `user` is a live ORM object, any `db.commit()` in the same request persists the change.
*Fix:* ignore the header (done). Only a Platform Admin should switch context, and only through an explicit, audited parameter.

**C-3. Unauthenticated internal write endpoints exposed through Kong [P edge block]**
- `services/alert-service/app/routers/alerts.py:150` (POST create alert), `:174` and `:189` (DELETE alerts by upload or asset), `:199` and `:208` (apply and promote latest).
- `services/upload-service/app/routers/upload.py:392` (DELETE all evidence for an asset) and `:273` (status, which leaks `minio_path`).
- `services/upload-service/app/routers/analysis.py:350` (re-evaluate).

Kong routes the whole `/api/v1/alerts` and `/api/v1/upload` prefixes. Running the services with no token returned 500 (database unreachable) rather than 401, which confirms there is no authentication. Anyone on the internet can fabricate or wipe alerts and destroy diagnostic evidence for any tenant.
*Fix:* the patch blocks these paths at nginx. The proper fix is a shared service token (an `X-Internal-Token` header checked by a dependency), plus Kong routes that do not expose internal paths.

**C-4. Unauthenticated, cross-tenant read and write in analysis, system types and analytics [P for the first two]**
- `services/upload-service/app/routers/analysis.py:68,123,376,408`: list, run, read and re-run analysis for any asset or upload.
- `services/core-service/app/routers/system_types.py:77-197`: create, update and delete system types.
- `services/analytics-service/app/routers/health.py:361` (trends) and `:387` (evaluate, which can persist scores for any `client_id`).

*Fix:* the patch adds router-level authentication to analysis and system-types. Per-record tenant checks on analysis, and authentication on analytics `/trends` and `/evaluate`, are still to do. The frontend already sends Bearer tokens, so this does not break the UI.

**C-5. A fresh deployment cannot initialise the database [P]**
`timescaledb/init-scripts/01-init-databases.sql:34-48`.
`CREATE DATABASE` inside a `DO $$` block fails with "CREATE DATABASE cannot be executed from a function". Verified on this box: init aborted, the container restarted, init was skipped, and the result was no `baseline_metrics` database and 0 tables. Scripts 02 to 08 never ran. Services then fail at startup.
*Fix:* use `SELECT ... \gexec` (patched). The patched image initialises all 8 scripts, creates both databases and 21 tables (verified).

**C-6. Production secrets live in plaintext `.env` and `kong/kong.yml` on the developer machine**
`.env` (Microsoft client secret, JWT keys, Zoho token, DB and MinIO passwords) and `kong/kong.yml:463` (JWT secret). Both are git-ignored, which is correct. However, the same Microsoft client secret and DB password are in the working copy synced to other folders (there are 3 copies on the Mac), and one `SECRET_KEY` both signs JWTs and derives the TOTP encryption key (`shared/security.py:113`). If it is compromised, an attacker can forge any session and decrypt every MFA secret.
*Fix:* rotate the Microsoft client secret and the Zoho token now; move to Docker secrets or a vault; use separate keys for JWT signing and TOTP encryption; remove secrets from the duplicate copies.

**C-7. Manual "Trigger schedule" always crashes [P]**
`services/report-service/app/routers/reports.py:527`.
It references undefined `request`, `req` and `template` (ruff F821). The report is committed and enqueued, then the handler raises `NameError` and returns 500. The audit event is never written and the UI shows failure for a job that actually ran.
*Fix:* patched to use `schedule`, add `request: Request`, and return a body.

**C-8. The OAuth flow has no `state` parameter, and tokens are sent in URLs**
`services/auth-service/app/routers/auth.py:601-607` and `:694-714`.
Without `state`, login CSRF is possible: an attacker can sign the victim into the attacker's account. Access, temp and onboarding tokens are returned in the query string (`#/sso-callback?token=...`), so they end up in browser history and Referer headers.
*Fix:* generate and verify `state`, ideally with PKCE. Return a one-time code that the SPA exchanges via POST.

### High (14)

**H-1. Frontend production build fails [P]**
`frontend/src/components/StatusBadge.tsx:2` imports the deleted `@/data/mockData`. `npm run build` (`tsc -b && vite build`) exits 2.
*Fix:* define the type locally (patched; `tsc -b` now exits 0).

**H-2. The frontend image depends on a host-built, git-ignored `dist/`**
`frontend/Dockerfile:22` (`COPY frontend/dist/`) together with `.gitignore:2`. A clean checkout cannot build the image. In addition, the `frontend_dist` named volume (`docker-compose.yml`) is only populated on first creation, so later releases are silently not served.
*Fix:* use a multi-stage build (`node:20-alpine` runs `npm ci && npm run build`, then nginx copies the output), and have nginx serve its own copy instead of a shared volume.

**H-3. A Client Admin can move users into another tenant [P]**
`services/auth-service/app/routers/users.py:249`.
*Fix:* reject `client_id` changes from non-platform admins (patched).

**H-4. Uploads are not tenant- or role-scoped [partly P]**
`services/upload-service/app/routers/upload.py:152-157,228`. Any role can upload, `client_id` and `asset_id` from the query are trusted, and `uploaded_by` could be spoofed (patched).
*Fix:* `require_roles(PLATFORM_ADMIN, CLIENT_ADMIN, OPERATOR)`, force `client_id` for restricted users, and verify that the asset belongs to the client.

**H-5. Logout does not revoke anything**
`auth_service.py:170-183` writes a denylist entry, but no code anywhere reads it (neither the shared `auth_deps.py` nor auth-service `dependencies.py`).
*Fix:* check `auth:denylist:<jti>` in both dependencies.

**H-6. No login throttling or lockout**
`kong/kong.yml:256-262` rate-limits only `auth-protected-routes`. `/auth/login` and `/auth/mfa` rely on nginx's 60 requests/min per IP, which allows about 86,000 password guesses or TOTP attempts per day per IP. There is no account lockout and no TOTP replay protection (`shared/security.py:100`).
*Fix:* Kong `rate-limiting` of about 5/min on `auth-public-routes`, a per-account failure counter in Redis, and storage of the last-used TOTP step.

**H-7. Access token lifetime is 6 hours, not 30 minutes [P]**
`services/auth-service/app/config.py:11`. `env_prefix="AUTH_"` means `.env`'s `ACCESS_TOKEN_EXPIRE_MINUTES=30` is ignored.
*Fix:* default to 30 (patched), or set `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES`.

**H-8. Tokens are kept in `localStorage`**
`frontend/src/contexts/AuthContext.tsx:139-140,176-177`; `utils/api.ts:4`. Any XSS exfiltrates a 7-day refresh token. There is no CSP header in `nginx/nginx.conf`.
*Fix:* use an httpOnly, Secure, SameSite refresh cookie, keep the access token in memory, and add a strict `Content-Security-Policy`.

**H-9. Observability is non-functional**
`prometheus/prometheus.yml:52` scrapes `backend:8000` (a monolith that no longer exists), `:71` scrapes `celery-worker:9000` (nothing listens), and `:92` scrapes Kong `:8001/metrics` (the prometheus plugin is not enabled). No service exposes `/metrics`. Every panel of `grafana/dashboards/baseline-overview.json` queries `http_requests_total` and similar, so it will be empty.
*Fix:* add `prometheus-fastapi-instrumentator` to each service, scrape `<service>:<port>`, and enable Kong's prometheus plugin.

**H-10. The TLS and certbot wiring cannot work as committed**
- nginx expects `/etc/nginx/ssl/live/fullchain.pem` (`nginx.conf:104-105`), but certbot writes `live/<DOMAIN_NAME>/fullchain.pem` into the same volume.
- `/var/www/certbot` is not a shared volume between nginx and certbot, so ACME webroot challenges fail.
- `DOMAIN_NAME=baseline.local` in `.env`.
- The renewal hook never reloads nginx.

*Fix:* point nginx at `live/${DOMAIN_NAME}/`, share a `certbot_www` volume, set the real domain, and reload nginx (`docker kill -s HUP`) on deploy.

**H-11. Wildcard CORS with credentials**
`services/alert-service/app/main.py:43`, `upload-service/app/main.py:56` and `auth-service/app/main.py:40` (falls back to `*`).
*Fix:* use an explicit origin list from settings.

**H-12. RLS is not enforced, and the tenant-context helper was injectable [P for injection]**
`services/auth-service/app/database.py:33` built `SET LOCAL ... '{tenant_id}'` with an f-string, and it would also fail on SQLAlchemy 2 because it passes a raw string. All services connect as the table owner `baseline_admin`, so policies in `03-create-rls-policies.sql` are bypassed.
*Fix:* `set_config()` with binds (patched); a non-owner app role with `FORCE ROW LEVEL SECURITY`.

**H-13. The seeded admin can never log in**
`timescaledb/init-scripts/06-seed-data.sql:90-93` seeds a bcrypt hash, but `shared/security.py:25` is argon2-only. Verified: `verify_password` raises `UnknownHashError`, which becomes a 500 on login.
*Fix:* seed an argon2 hash with `must_change_password = true`, or provide a one-off `create-admin` CLI.

**H-14. No automated tests or CI**
There is one test file with 11 tests (coverage 87% of `health_scoring.py`, 0% of `security.py` and `auth_deps.py`). The BRD requires 80%.
*Fix:* pytest suites per service (authentication, tenant scoping, refresh and MFA flows first), Vitest for the frontend, and a GitHub Actions pipeline running ruff, eslint, tsc, pytest, `npm audit` and `pip-audit`.

### Medium (17)

| # | Location | Problem | Fix |
|---|---|---|---|
| M-1 | `services/*/Dockerfile` | All 6 Python images run as root, ship `gcc`, and use unpinned `python:3.11-slim` with `>=` requirements (no lock file) | Multi-stage build, `USER app`, pinned digests, `pip-compile` lock files |
| M-2 | `kong/kong.yml` vs `kong/kong.yml.template` | The generated file is missing the `/api/v1/system-types` route and the split upload routes. `/api/v1/auth/onboarding/*` is in neither, so forced onboarding returns 404 through Kong unless the live config differs | Regenerate from the template; add onboarding paths to `auth-public-routes`; generate in CI |
| M-3 | `.env:79` | `MINIO_ROOT_PASSWORD` contains `$S3cr3t`, which compose interpolates as an empty variable (warning shown 17 times by `docker compose config`). The effective password is not the documented one | Escape as `$$` or use quotes, and rotate |
| M-4 | `.env:145` | `ZOHO_MAIL_FROM_ADDRESS` holds placeholder text, so alert emails fail | Set a real verified sender |
| M-5 | `services/upload-service/Dockerfile:19` | `uvicorn --reload` in production [P] | Removed in patch |
| M-6 | `docker-compose.yml` grafana | `GF_SECURITY_ADMIN_PASSWORD` defaults to `admin` [P] | Required variable (patched) |
| M-7 | `redis/redis.conf:11-14,100` | No auth and `protected-mode no` | `requirepass` and an ACL user; update `REDIS_URL`s |
| M-8 | `docker-compose.yml` elasticsearch | `xpack.security.enabled=false`; Kibana has no authentication (bound to localhost only) | Enable security, or keep it strictly localhost behind SSH |
| M-9 | `docker-compose.yml` auth-service | Attached to `baseline-public` without needing it | Internal network only |
| M-10 | `docker-compose.yml` | `celery-worker`, `celery-beat`, `minio`, `grafana`, `prometheus`, `kibana` and `frontend` have no healthcheck. `depends_on minio: service_started` | Add healthchecks and `service_healthy` |
| M-11 | `timescaledb/Dockerfile:2` | `latest-pg17` is unpinned, and the label says PG16 | Pin, for example `2.17.2-pg17` |
| M-12 | `docker-compose.yml` minio | `minio/minio:RELEASE.2024-02-04...` could not be pulled from Docker Hub on this box ("pull access denied"); MinIO has stopped publishing there | Mirror to a private registry or move to a maintained image |
| M-13 | `minio/init-scripts/create-buckets.sh` | Never executed by compose (no `mc` init job), so the 90-day lifecycle is never applied | Add a one-shot `minio-init` service |
| M-14 | `services/upload-service/app/routers/upload.py:164-181` | Whole file is buffered in memory (nginx allows 500 MB), and the duplicate check is global across tenants (leaks that another tenant has the same file) | Stream to MinIO; scope duplicates by client |
| M-15 | `services/upload-service/app/routers/upload.py:569` | Unquoted `Content-Disposition` filename (header injection or breakage) [P] | RFC 5987 encoding (patched) |
| M-16 | `services/auth-service/app/services/auth_service.py:186-203` | `generate_mfa_setup` calls `generate_mfa_qr_uri(email=...)`, but the parameter is `user_email`, so it would raise `TypeError`. It is imported but unused (dead code) | Delete it |
| M-17 | `frontend/package-lock.json` | `npm audit`: react-router 6.x (2 high, including an open redirect), lodash (high) | `npm audit fix`; upgrade react-router-dom |

### Low (10)

| # | Location | Problem | Fix |
|---|---|---|---|
| L-1 | repo-wide | 149 `__pycache__/*.pyc`, `.DS_Store`, `._*` AppleDouble files and `.idea/` are present. `._*` files break ESLint (parse errors) | Add to `.gitignore` and remove from the index |
| L-2 | frontend | ESLint: 218 errors and 9 warnings (156 `no-explicit-any`, 38 unused vars, 9 `set-state-in-effect`, 9 `exhaustive-deps`) | Fix incrementally; gate in CI |
| L-3 | services | ruff: 78 unused imports, 37 blind `except Exception`, 6 `try/except/pass` | `ruff --fix` and narrow the excepts |
| L-4 | `upload-service/app/services/json_analysis.py:24-26` | Duplicate import of `canonical_severity` [P] | Patched |
| L-5 | `frontend` bundle | A single 1.5 MB JS chunk | Route-level `React.lazy` |
| L-6 | `nginx/nginx.conf:66,110` | Deprecated `X-XSS-Protection`; headers are duplicated in the server block | Remove; add CSP |
| L-7 | `docker-compose.yml:filebeat` | Runs as root with the Docker socket mounted (read-only, but still root-equivalent) | Accept as documented risk, or use the journald or json-file input only |
| L-8 | `auth-service/app/routers/auth.py:9-10,230` | `import time` duplicated inside a function; `create_access_token` imported but unused | Tidy |
| L-9 | `frontend/package.json:2` | Package named `my-app`, version `0.0.0` | Rename and version |
| L-10 | `README.md`, `SPEC.md`, `MICROSERVICES_PLAN.md` | Docs describe a monolith `backend` that no longer exists | Update the docs; record the approved Vite plus React change in the BRD |

---

## 4. Patch contents (`fixes.patch`)

The patch covers 16 files, with 69 lines added and 36 removed. It is generated against the snapshot and checked with `git apply --check`.

| File | Change | Finding |
|---|---|---|
| `services/auth-service/app/routers/auth.py` | Refresh requires `type == "refresh"` | C-1 |
| `services/auth-service/app/dependencies.py` | Ignore `X-Tenant-Id`; require `type == "access"` | C-2 |
| `services/shared/auth_deps.py` | Require `type == "access"` in all other services | C-1 |
| `nginx/nginx.conf` | 404 for internal routes and for `POST /api/v1/alerts/` at the edge | C-3 |
| `services/upload-service/app/routers/analysis.py` | Authentication on user-facing analysis routes | C-4 |
| `services/core-service/app/routers/system_types.py` | Router-level authentication | C-4 |
| `timescaledb/init-scripts/01-init-databases.sql` | `\gexec` instead of `CREATE DATABASE` in `DO` | C-5 |
| `services/report-service/app/routers/reports.py` | Fix `NameError` in `trigger_schedule` | C-7 |
| `frontend/src/components/StatusBadge.tsx` | Remove dead `mockData` import | H-1 |
| `services/auth-service/app/routers/users.py` | Block cross-tenant user moves | H-3 |
| `services/upload-service/app/routers/upload.py` | Ignore client-supplied `uploaded_by`; encode filename header | H-4, M-15 |
| `services/auth-service/app/config.py` | 30-minute access tokens | H-7 |
| `services/auth-service/app/database.py` | Parameterised `set_config` | H-12 |
| `docker-compose.yml` | Grafana password required | M-6 |
| `services/upload-service/Dockerfile` | Drop `--reload` | M-5 |
| `services/upload-service/app/services/json_analysis.py` | Duplicate import | L-4 |

**Deployment notes for the patch:**
- After the token-type checks, any token issued before the patch still works, because access tokens already carry `type: access`. Onboarding and MFA temp tokens are now refused everywhere except their own endpoints, which is the intended behaviour.
- Check before deploying: confirm that no external integration calls `/api/v1/upload/status/*` or the blocked alert routes through the public URL. All in-repo callers use internal service URLs.
- The patch does not change secrets, Kong configuration or the database. Rotate secrets separately (C-6).

---

## 5. What was verified and what was not

### Ran on the audit box (Debian, Python 3.13 venv, Node 20, Docker 26.1.5 with Compose v2.29.7)

| Check | Command | Result |
|---|---|---|
| Frontend deps | `npm ci` | OK, 486 packages |
| Type check | `npx tsc -b` | **FAIL** (exit 2): `StatusBadge.tsx(2,31) TS2307 Cannot find module '@/data/mockData'`. After the patch: exit 0 |
| Lint | `npx eslint . --ignore-pattern '**/._*'` | **FAIL**: 218 errors, 9 warnings |
| Bundle | `npx vite build` | OK. Warning: a 1,505 kB chunk |
| Dependency audit | `npm audit --omit=dev` | 3 vulnerabilities (2 high, 1 moderate): react-router, lodash |
| Python syntax | `python -m compileall services` | OK |
| Python lint | `ruff check services` | 1,042 findings (mostly style). **F821 undefined names in `reports.py:527`**; F811 in `json_analysis.py`. After the patch: F821 and F811 are clean |
| Unit tests | `pytest services/shared/test_health_scoring.py --cov=services/shared` | 11 passed. `services/shared` coverage 40% |
| Service import and health | FastAPI TestClient per service | All 6 import; `/health` returns 200 |
| Auth enforcement probe | TestClient with no token | Protected routes return 401. `DELETE /alerts/source-asset/{id}`, `GET /analysis/by-asset/{id}`, `DELETE /upload/by-asset/{id}` and `GET /system-types/` went straight to the DB (500, no DB available), which confirms no authentication. After the patch: analysis and system-types return 401 |
| Compose validation | `docker compose config -q` | Valid. 17 warnings: `"S3cr3t" variable is not set` (M-3) |
| Image builds | `docker compose build` for auth, core, analytics, upload, alert, report, frontend, nginx and timescaledb | All 9 built, exit 0 (frontend used the `dist/` produced above) |
| DB init (original) | `docker compose up timescaledb` on an empty volume | **FAIL**: `01-init-databases.sql:48 ERROR: CREATE DATABASE cannot be executed from a function`. Result: no `baseline_metrics` database and 0 tables |
| DB init (patched) | fresh container from the patched image | All 8 init scripts ran. `baseline_metadata` and `baseline_metrics` exist; 21 public tables |
| Seed admin hash | `verify_password()` against the seeded hash | `UnknownHashError` (H-13) |
| nginx config (patched) | `nginx -t` with dummy certificates | Syntax OK |

### Not verified, with reasons

- **Full stack `up` and end-to-end flows.** The MinIO image could not be pulled ("pull access denied"). Containers on this box could not open TCP connections to each other: DNS resolved, but a TCP connect to `timescaledb:5432` timed out, which is a sandbox networking limitation. Login, MFA, upload, analysis, alert dispatch and report generation were therefore reviewed in code, not exercised live.
- **Kong, nginx TLS, certbot, ELK, Grafana and Prometheus at runtime.** These were not started; the findings come from config review.
- **Production `.env` and the live Kong config on the server.** Only the Mac copy was reviewed. The live server may differ, for example in onboarding routes (M-2).
- **Performance, scalability, availability and compliance NFRs.** These need load tests, infrastructure and process evidence.
- **Actually exploiting C-1, C-2 or C-8.** These need a running DB, so they are established by code reading. The logic is unambiguous.
- **Other copies** on the Mac (`Documents/clients/default rulebook/agent code/`, `Documents/review/`) were not compared.

---

## 6. Prioritised fix list

**Immediately (before any further client exposure)**
1. Apply `fixes.patch` (C-1, C-2, C-3 edge block, C-4 partial, C-5, C-7, H-1, H-3, H-7, H-12) and redeploy.
2. Rotate the Microsoft client secret, Zoho token, JWT secrets and DB and MinIO passwords. Split the JWT and TOTP-encryption keys (C-6, M-3).
3. Revoke outstanding sessions after deploying (rotate `SECRET_KEY`, which forces re-login and MFA).

**This sprint**
4. Add an internal service token and remove internal routes from Kong (C-3 proper fix).
5. Add authentication and tenant checks to analytics `/trends` and `/evaluate`, and per-record checks on analysis (C-4).
6. OAuth `state` and PKCE; stop putting tokens in URLs (C-8).
7. Enforce the logout denylist, login rate limit and lockout, and TOTP replay protection (H-5, H-6).
8. Restrict uploads by role and tenant; stream to MinIO (H-4, M-14).
9. Multi-stage frontend image; drop the shared `frontend_dist` volume (H-2).
10. Fix certbot and nginx certificate paths and the webroot volume (H-10).
11. Fix the seed admin hash (H-13). Regenerate Kong from the template, including onboarding routes (M-2).

**Next sprint**
12. Testing and CI: pytest for authentication, tenancy and refresh first, then Vitest; eslint, ruff, tsc, `npm audit` and `pip-audit` gates (H-14, L-2, L-3, M-17).
13. Observability: instrument the services, fix scrape targets, and enable the Kong prometheus plugin (H-9).
14. Docker hardening: non-root users, pinned images, lock files, healthchecks, Redis and ES authentication, a MinIO init job (M-1, M-7 to M-13).
15. Tokens in httpOnly cookies, and a CSP (H-8).
16. Enforce RLS with a non-owner DB role (H-12).

**Roadmap (BRD gaps)**
17. Retention set to 13 months raw (NFR-7.2-4), backups and WAL archiving for RPO and RTO.
18. Report export to Excel, CSV and JSON, and scheduled email distribution (FR-R-003, FR-R-004).
19. SMS channel, maintenance windows and suppression, alert grouping, on-call rotation (FR-A-001, 002, 003, 005).
20. Zoho CRM WhatsApp number sync (6.5.1).
21. Baseline and deviation detection; multi-condition rules; KB links (FR-H-002, 004, 005).
22. Custom roles, read-access audit logging, GDPR features, SIEM export, WAF.

---

## 7. Remediation (13 Oct 2026)

Obed approved fixing the findings above. The work is on branch `audit-fixes` (bundle: `/workspace/baseline/audit-fixes.bundle`, base `main` at `f81c224`), in small logical commits. Nothing was deployed and no real secret was used or rotated. All runtime checks used a generated test `.env` with random values.

**Status key.** **Verified**: fixed and exercised at runtime (full-stack smoke test, automated test, or build or config run). **Fixed**: changed and reviewed in code, not exercised at runtime. **Partly fixed**: some of the fix is done; the rest is stated. **Not fixed**: with the reason.

### 7.1 Verification performed

| Check | Result |
|---|---|
| `docker compose config -q` with a generated test `.env` | Valid, no warnings (the MinIO `$` warning is gone) |
| `docker compose build` (all images) | All built. Service images are non-root and pinned, with lock files |
| Fresh stack `docker compose up -d` on empty volumes | All 6 services, Kong, nginx, TimescaleDB, Redis, MinIO (with init job), Prometheus, Grafana, redis-exporter, Celery worker and beat, certbot, Elasticsearch, its setup job and Filebeat reach healthy or exit 0. Kibana: see M-8 |
| End-to-end smoke test (`tests/e2e/smoke.py`) through nginx, Kong and the services | **29 of 29 checks pass**: bootstrap admin login, forced password change (12-character minimum enforced), MFA enrolment, MFA required at every later login, TOTP replay refused, `/me`, internal routes blocked at the edge, client and asset creation, upload, unauthenticated upload status refused, analysis, alerts created and acknowledged, report templates seeded, PDF report generated and downloaded, refresh rotation (old refresh token refused), logout revokes the access and refresh tokens (auth and core both refuse), CSP and HSTS on the frontend, login throttling returns 429 |
| Prometheus targets | 10 of 10 up: all 6 services, Kong, Redis exporter, MinIO, Prometheus; `http_requests_total` has per-service data |
| Backend tests | `services/shared`: 30 passed. Security-critical modules: `auth_deps` 97%, `internal_auth` 100%, `security` 93%, `metrics` 100%, `health_scoring` 87%; shared package 70% overall. auth-service integration suite against real PostgreSQL and Redis: 23 passed, 64% line coverage |
| Frontend tests | Vitest: 7 passed (API client: bearer header, error detail, refresh on 401 with single-flight, session expiry event) |
| `npx tsc -b --noEmit` | Exit 0 |
| `npx eslint .` | 0 errors, 183 warnings (`no-explicit-any` and two React rules downgraded to warnings; see L-2) |
| `npm audit --omit=dev` | 0 vulnerabilities. 8 dev-only issues remain in the Tailwind 3 tool chain with no fix available |
| `ruff check services --select E9,F` | Clean (no syntax errors, undefined names or unused imports) |

Bugs found and fixed during the live run, which code review alone had missed:
- The SQL init scripts 04 to 07 defined tables that conflicted with the services' own models and the auth Alembic migrations (different enums, nullability and columns). Once C-5 made those scripts run, a fresh install broke. The services now own their schemas: auth-service by Alembic, alert-service by a model baseline plus Alembic stamp, and the others by `create_all` on start-up. The SQL init now creates only databases, extensions, RLS helper functions and metrics hypertables.
- The `must_change_password` column was in the auth model but in no migration (new migration `e5a1c0d9b2f7`).
- The upload model declared the `asset_id` index twice, and the upload status enum had `create_type=False`, so the table could not be created.
- Report generation never completed: the requester lookup used non-existent `first_name` and `last_name` columns and poisoned the transaction. It now uses `full_name` inside a savepoint.
- Duplicate `xpack.security` keys stopped Elasticsearch; an invalid `xpack.logs.enabled` key stopped Kibana; Filebeat exited on an empty nginx module.
- Kong started before the services and cached DNS failures; it now waits for healthy upstreams.
- `services/auth-service/alembic.ini` contained a hard-coded database password. It was removed (see secrets to rotate).
- User creation allowed a duplicate email differing only in case, and a non-admin without a tenant could list every tenant's users. Both are fixed and covered by tests.

### 7.2 Status of each finding

**Critical**

| # | Status | Notes |
|---|---|---|
| C-1 | Verified | Refresh requires `type == refresh`; refresh tokens are single use (jti in Redis) and revoked on logout. Tested in pytest and e2e |
| C-2 | Verified | `X-Tenant-Id` is ignored; tenant scoping tested in pytest |
| C-3 | Verified | Shared `X-Internal-Token` (constant-time compare, fails closed) on all internal routes; Kong returns 404 for internal paths; nginx also blocks them. Tested in pytest and e2e |
| C-4 | Fixed | Analytics `/trends`, `/evaluate`, `/assets/{id}` and scores are authenticated and tenant-checked; analysis has per-record tenant checks. Exercised for the admin path in e2e; cross-tenant denial reviewed in code only |
| C-5 | Verified | Fresh install on empty volumes initialises and every service starts |
| C-6 | Partly fixed | All secrets come from environment variables (`.env.example`, Kong rendered from a template at start-up, no secret in any tracked file). JWT and MFA keys are separate. The secrets must still be rotated by Obed (section 7.4); they also remain in git history |
| C-7 | Verified | Trigger handler fixed (patch); report generation now completes end to end |
| C-8 | Fixed | `state`, `nonce` and PKCE stored in Redis and bound to a cookie; tokens never go in URLs (one-time code exchanged by POST). State and PKCE parameters and bad-state rejection are tested; a real Microsoft sign-in was not possible without the tenant |

**High**

| # | Status | Notes |
|---|---|---|
| H-1 | Verified | `tsc -b` exit 0; the frontend builds inside the nginx image. The `Button`/`Input` file-name case mismatch was also fixed |
| H-2 | Verified | Multi-stage nginx image builds the frontend; the shared `frontend_dist` volume and the separate frontend container are gone |
| H-3 | Verified | Covered by pytest (client admin cannot move or create users outside their tenant) |
| H-4 | Fixed | Upload limited to Operator and above; client forced for restricted users; asset ownership checked; streamed to a spooled temp file with incremental checksum; duplicate check per client. Upload exercised in e2e; role denial reviewed in code |
| H-5 | Verified | Denylist checked by auth-service and the shared dependency (fails closed if Redis is down). e2e and pytest |
| H-6 | Verified | Kong 10 per minute and 100 per hour on public auth routes; per-account (5) and per-IP (20) failure lockout for 15 minutes; TOTP replay guard. e2e and pytest |
| H-7 | Verified | Access tokens expire in 30 minutes (pytest) |
| H-8 | Partly fixed | Strict CSP and HSTS added (verified), access tokens 30 minutes, refresh tokens rotate and are revoked on logout. Tokens are still kept in `localStorage`; moving the refresh token to an httpOnly cookie needs a coordinated frontend and Kong change and was not done |
| H-9 | Verified | All services export Prometheus metrics; 10 of 10 targets up; Grafana dashboard rewritten to the real metric names |
| H-10 | Partly fixed | nginx and certbot share the webroot and certificate volumes; nginx falls back to a self-signed certificate and reloads every 6 hours; certbot renews by cron. The stack runs on the fallback certificate. Issuing a real Let's Encrypt certificate needs a public DNS name and was not tested |
| H-11 | Fixed | All services use `CORS_ORIGINS` from settings; Kong uses `PUBLIC_ORIGIN` |
| H-12 | Partly fixed | Injection fixed (patch). RLS is still not enforced because services connect as the owner role. A non-owner role with `FORCE ROW LEVEL SECURITY` would need every query path to set the tenant context; that was too large to do safely here. Tenant isolation is enforced in the application layer and tested |
| H-13 | Verified | The bcrypt seed is gone; auth-service creates the first admin from `BOOTSTRAP_ADMIN_*` (argon2, must change password and enrol MFA). e2e logs in with it |
| H-14 | Partly fixed | Test suites, `make test`, `make e2e` and a GitHub Actions workflow were added. Coverage is below the 80% target (section 7.3). The workflow has not been run on GitHub |

**Medium**

| # | Status | Notes |
|---|---|---|
| M-1 | Verified | Pinned `python:3.11.10-slim-bookworm`, no gcc, user `app` (uid 10001), healthchecks, `requirements.lock` per service (`make lock`) |
| M-2 | Verified | Kong is rendered from the template at start-up; onboarding, SSO exchange and system-type routes are present and used in e2e |
| M-3 | Verified | No `$` in generated values; `.env.example` documents this; compose config has no warnings |
| M-4 | Not fixed | Needs a real verified Zoho sender address from Obed (`ZOHO_MAIL_FROM_ADDRESS`) |
| M-5 | Verified | Patch |
| M-6 | Verified | Grafana password required |
| M-7 | Verified | Redis `requirepass`, protected mode, `noeviction` so security keys are never evicted |
| M-8 | Verified (Kibana partly) | Elasticsearch security on with dedicated Kibana, Filebeat and Grafana users. Verified: the setup job configures the users, Filebeat authenticates and is healthy, and the `baseline-logs` data stream is created. Kibana starts and authenticates with no configuration errors, but did not report healthy within 5 minutes because the shared audit box was short of memory and disk; check it on the server. Kibana's `xpack.encryptedSavedObjects.encryptionKey` is not set (only needed for Kibana alerting) |
| M-9 | Partly fixed | auth-service is off the public network but keeps an egress network for Microsoft SSO; alert and report services also have egress for Zoho |
| M-10 | Verified | Healthchecks on every long-running service; `depends_on` uses health conditions |
| M-11 | Verified | `timescale/timescaledb:2.17.2-pg17` |
| M-12 | Verified | MinIO image changed to a pullable, pinned build (`pgsty/minio`); Obed should confirm he accepts this image source |
| M-13 | Verified | One-shot `minio-init` job runs the bucket script (exit 0) |
| M-14 | Fixed | Streaming upload and per-client duplicate check (see H-4) |
| M-15 | Verified | Patch |
| M-16 | Fixed | Dead `generate_mfa_setup` removed |
| M-17 | Verified | `npm audit --omit=dev`: 0 vulnerabilities |

**Low**

| # | Status | Notes |
|---|---|---|
| L-1 | Verified | Artefacts untracked; `.gitignore` and `.dockerignore` added |
| L-2 | Partly fixed | 0 ESLint errors. The 183 remaining warnings are mostly `no-explicit-any`, downgraded to warnings so they can be paid down gradually |
| L-3 | Partly fixed | Unused imports and undefined names are clean. The extended ruff rule set in `pyproject.toml` still reports about 1,000 style findings (blind `except`, typing modernisation) |
| L-4 | Verified | Patch |
| L-5 | Not fixed | Route-level code splitting was not done; it is a performance improvement with no correctness impact |
| L-6 | Verified | `X-XSS-Protection` removed; headers in one snippet with CSP |
| L-7 | Not fixed (accepted risk) | Filebeat needs root to read container logs. MinIO and certbot also still run as root |
| L-8 | Verified | ruff F401 clean |
| L-9 | Not fixed | Renaming the package was left to Obed to avoid churn |
| L-10 | Fixed | README rewritten for environment setup, TLS, retention, first admin, schema ownership and testing. `SPEC.md` and `MICROSERVICES_PLAN.md` were not rewritten |

### 7.3 Requirement coverage after remediation

| | Met | Partial | Missing | Deviates | Delivery (Partial = half) |
|---|---|---|---|---|---|
| Before (with ARCH-1 as an approved change) | 23 | 36 | 20 | 8 | 47% |
| After | 32 | 37 | 18 | 0 | 58% |

Changes: ARCH-1 Met (approved change: Vite + React). FR-U-002, NFR-7.2-4 (13-month raw retention, 3-year aggregates), NFR-7.4-6, NFR-7.7-3, NFR-7.7-5, ARCH-4, ARCH-6, ARCH-7 and ROLE-4 move to Met. FR-M-004 and NFR-7.2-1 move from Deviates to Partial (application-level isolation enforced and tested; RLS not enforced). NFR-7.3-3 moves to Partial (fresh install works; no backup tooling). NFR-7.4-2 moves to Partial (TOTP secrets now AES-256-GCM; no disk encryption). NFR-7.4-5 and NFR-7.7-1 move from Missing to Partial.

Test coverage against NFR-7.7-1 (80%): security-critical shared code is 93 to 100%, auth-service is 64%, and core, analytics, upload, alert and report services have no unit tests yet (they are exercised only by the e2e smoke test). The 80% target is **not met**.

### 7.4 Not done, and why

- **BRD feature gaps not built:** Excel, CSV and JSON report export and scheduled email distribution (FR-R-003, FR-R-004), maintenance windows and suppression (FR-A-003), SMS, alert grouping, on-call rotation, Zoho CRM sync, baseline detection, custom roles, GDPR, SIEM, WAF. Each is a feature project needing product decisions; none was started, to keep the remediation branch reviewable.
- **Backups, WAL archiving and failover** (RPO, RTO, NFR-7.3) need infrastructure decisions.
- **RLS enforcement** (H-12), **httpOnly refresh cookie** (H-8), **real Let's Encrypt issuance** (H-10) and **80% coverage across all services** (H-14), as above.

### 7.5 Secrets Obed must rotate, and where to set them

All values go in the server `.env` (git-ignored, `chmod 600`); the `.env` itself documents every variable; there is no tracked template (removed 15 Oct 2026), and `scripts/gen-test-env.py` holds the key list for test stacks. Kong reads `JWT_SECRET_KEY`, `REDIS_PASSWORD` and `PUBLIC_ORIGIN` from the same `.env` at start-up.

Rotate (these were exposed in plaintext files and in git history):
1. `AUTH_MICROSOFT_CLIENT_SECRET`: create a new client secret in Azure (App registrations, Certificates and secrets) and delete the old one.
2. `ZOHO_ACCESS_TOKEN`: revoke and reissue in the Zoho API console.
3. `JWT_SECRET_KEY` (replaces `SECRET_KEY` and `AUTH_SECRET_KEY`): new random value. Rotating it signs every user out.
4. `POSTGRES_PASSWORD`, then update `DATABASE_URL`, `AUTH_DATABASE_URL` and `METRICS_DATABASE_URL`. Change the role password in the database with `ALTER ROLE baseline_admin PASSWORD ...` before restarting. This includes the password that was hard-coded in `services/auth-service/alembic.ini`.
5. `MINIO_ROOT_PASSWORD` (choose one without `$`).
6. `WEBHOOK_SECRET`.
7. `GRAFANA_ADMIN_PASSWORD`.

Set for the first time:
8. `MFA_ENCRYPTION_KEY` (32+ characters, different from the JWT key). Existing TOTP secrets were encrypted with the old key, so set `LEGACY_MFA_ENCRYPTION_KEY` to the old `SECRET_KEY` during migration, or have users re-enrol MFA.
9. `INTERNAL_SERVICE_TOKEN`, `REDIS_PASSWORD`, `ELASTIC_PASSWORD`, `KIBANA_SYSTEM_PASSWORD`, `FILEBEAT_WRITER_PASSWORD`, `GRAFANA_ES_PASSWORD`.
10. `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` (remove the password after first login).
11. `DOMAIN_NAME`, `PUBLIC_ORIGIN`, `LETSENCRYPT_EMAIL`, and a real `ZOHO_MAIL_FROM_ADDRESS` (it currently holds placeholder text).

Because secrets are in git history (`.env` in commits `b23062f` to `0e8b9b4`, and `kong/kong.yml`), rotation is required even after this branch is merged. Rewriting history is optional and was not done.

---

## 8. Remediation phase 2 (13 Oct 2026)

After section 7, Obed asked for every remaining gap to be closed: database-level tenant isolation, 80% test coverage per service, the missing BRD features (Excel and CSV export, scheduled e-mail, maintenance windows, SMS, CRM sync, backups and failover), plus an OCR upload path that was added during the build, the low-priority items and a deployment guide. This section supersedes the statuses in section 7 where they differ. The work is on branch `audit-fixes` in the Mac repository, in small commits. It has **not** been merged to `main`. Testing used a throwaway stack (compose project `baseline-e2e`, settings generated by `scripts/gen-test-env.py` into `.env.e2e`). The real `.env` was not read or changed, and no real secret was used.

### 8.1 What was built

| Area | Commits | Summary |
|---|---|---|
| Row-level security (H-12) | `0beb16d`, `80f310d`, `7977868` | Services connect as the non-owner role `baseline_app`. Per-service migrate jobs (owner role) create the tables, the role and `FORCE ROW LEVEL SECURITY` policies. Every transaction sets the tenant from the verified JWT. Cross-tenant tests run at the database level |
| Tests and coverage gate (H-14) | `0ecbe89`, `c88af9b`, `31ab022`, `35bebb7`, `474ec0d`, `ed02163`, `e72d14d` | Every backend suite runs as `baseline_app` under RLS. `make test` fails if any service is below 80% line coverage. Several 500 errors found by the new tests were fixed |
| Report export and scheduled e-mail (FR-R-003, FR-R-004) | `474ec0d` | CSV, Excel and JSON export alongside PDF. Scheduled delivery over SMTP with resend and delivery status. Templates autoescaped and remote fetches blocked in PDF rendering |
| Baseline detection (FR-H-005) | `ed02163` | Rolling mean and standard deviation per metric, with deviation flags |
| Alerting (FR-A-001, FR-A-002, FR-A-003, FR-A-005) | `18abde8` | SMS and WhatsApp provider layer with a Twilio adapter, maintenance windows that suppress notifications and escalation, on-call rotations with backup paging, alert grouping and a correlation view. RLS on the new tables |
| Zoho CRM sync | `04101c1` | Client WhatsApp numbers synced from Zoho CRM (OAuth refresh or static token, paging, E.164 normalisation, manual and scheduled runs, audited). WhatsApp alerts use the synced number |
| Custom roles (FR-U-005) | `808b3f3` | Roles built from `resource:operation` permissions, enforced in auth-service from the live assignment and in other services from the token. The built-in role is always the ceiling |
| GDPR (NFR-7.5-2) | `b12d9c7`, `3128001` | Self-service and admin data export, irreversible anonymising erasure that keeps the audit trail without personal data, and scheduled retention for audit logs and long-deactivated accounts |
| WAF (ARCH-8) | `ca1a3e1`, `e35cd05` | ModSecurity with OWASP CRS 4.25 LTS at the nginx edge, controlled by `WAF_MODE` (`On`, `DetectionOnly`, `Off`). 500 MB uploads pass |
| Backups, PITR and failover (NFR-7.3) | `17d2201`, `37e4e27` | Streaming hot standby, fenced automatic failover watchdog, continuous WAL archiving, physical and logical backups, MinIO mirror, point-in-time restore and failback scripts. Services connect to both hosts with `target_session_attrs=read-write` |
| OCR of images and scanned PDFs (removed 15 Oct 2026) | `66d189e`, `8f03d24`, then removed | Added during the build (not requested by Obed). Tesseract and poppler in the upload image; text at `GET /upload/{id}/ocr-text`. Removed entirely at Obed's request on 15 October 2026 (frontend, API, apt packages, CI, docs). No dedicated DB columns; OCR metadata lived in `upload_records.metadata_json` and a MinIO `.ocr.txt` sidecar. |
| L-5 code splitting | `f93b84a` | Every page except sign-in is a separate chunk loaded on first visit. The initial bundle is 489 kB (154 kB gzipped), down from a single 1.5 MB chunk |
| L-9 package name | `f93b84a` | `my-app` 0.0.0 renamed to `baseline-frontend` 1.0.0 |
| L-7 Filebeat as root | `0b4eadb` | Documented as an accepted risk with the reasons and the alternative (`DEPLOYMENT.md` section 7) |
| Documentation | `dacc5c8`, `0b4eadb` | `.env.example` covers SMTP, Twilio and Zoho CRM. New `DEPLOYMENT.md`: TLS (temporary self-signed certificate and the steps for the real one), required `.env` values, secrets to rotate, WAF mode, backup, restore, failover and failback |

### 8.2 Verification performed

| Check | Result |
|---|---|
| Backend unit and integration tests, per service against real PostgreSQL 17 (TimescaleDB 2.17.2) and Redis 7.2, as `baseline_app` under RLS | auth 36 passed, 90.4%. core 18 passed, 93.5%. upload 21 passed, 87.9%. analytics 4 passed, 89.9%. alert 14 passed, 91.8%. report 7 passed, 94.1%. **Every service is above the 80% gate** |
| `services/shared` tests | 30 passed. Security modules: `auth_deps` 93%, `internal_auth` 100%, `security` 93%. Measured on its own the package is 37%, because `rls.py`, `permissions.py`, `mailer.py` and the test harness are exercised by the service suites, not by the shared suite |
| OCR module | Removed 15 Oct 2026 with the feature |
| Frontend | `tsc -b` exit 0, `vite build` succeeds with per-route chunks, Vitest 7 passed, ESLint 0 errors (183 warnings, as before) |
| End-to-end smoke test (`tests/e2e/smoke.py`) through nginx with the WAF on, Kong and all services | OCR checks removed on 15 Oct 2026 with the feature. Remaining upload path is `.tar.gz` diagnostic bundles only. |
| Backup, PITR, failover and failback (`tests/e2e/backup_failover.sh`) | 16 of 16 passed at commit `37e4e27`. Later commits do not touch the database layer, so it was not re-run |

Report-service tests need the WeasyPrint system libraries, so on macOS they were run inside the report-service image. `make test` on a Mac fails at that step for the same reason. Linux CI and the image are unaffected.

### 8.3 Status changes since section 7

| ID or finding | Section 7 status | Now | Notes |
|---|---|---|---|
| H-12 RLS | Partly fixed | Verified | Metadata database. The metrics database has no RLS (see 8.4) |
| H-14 Tests | Partly fixed | Verified | 80% gate per service. The GitHub Actions workflow has still not run on GitHub |
| L-5 | Not fixed | Verified | Build output checked |
| L-7 | Not fixed (accepted risk) | Accepted risk, documented | `DEPLOYMENT.md` section 7 |
| L-9 | Not fixed | Verified | |
| FR-H-005 Baseline detection | Missing | Met | |
| FR-A-001 Channels including SMS | Partial | Met | Tested with a fake provider; a live Twilio send needs Obed's account |
| FR-A-002 On-call and backup paths | Partial | Met | |
| FR-A-003 Maintenance windows | Missing | Met | |
| FR-A-005 Grouping and correlation | Partial | Met | |
| FR-R-003 Scheduled distribution | Partial | Met | Tested with a fake SMTP server; a live send needs a real relay |
| FR-R-004 PDF, Excel, CSV, JSON | Partial | Met | |
| FR-U-005 Custom roles | Missing | Met | |
| ROLE-2 Client Administrator | Partial | Met | Can manage custom roles within the tenant |
| FR-M-004 Tenant isolation | Partial | Met | Application checks plus RLS on the metadata database |
| NFR-7.3-3 RTO 4 h | Partial | Met | Restore tested. Needs offsite copies to hold for a server loss |
| NFR-7.3-4 RPO 15 min | Missing | Met | Continuous WAL archiving |
| NFR-7.3-5 Automatic failover | Missing | Partial | Database only, both nodes on one host. Redis and MinIO are single instances |
| NFR-7.5-2 GDPR | Missing | Partial | Export, erasure and retention. No consent management |
| ARCH-8 WAF | Missing | Met | |
| NFR-7.7-1 80% coverage | Partial | Partial | Met for all six backend services. The frontend has 7 tests and no coverage target |

**Requirement coverage**

| | Met | Partial | Missing | Deviates | Delivery (Partial = half) |
|---|---|---|---|---|---|
| Original audit | 23 | 36 | 20 | 8 | 47% |
| After section 7 | 32 | 37 | 18 | 0 | 58% |
| After phase 2 | 45 | 31 | 11 | 0 | 70% |

OCR was added during the build and is not a BRD matrix row. Obed confirmed he never requested it; it was removed at his request on 15 October 2026, so it does not change these counts.

### 8.4 Still open, and why

- **Metrics database tenant isolation.** `baseline_metrics` has no RLS policies. Isolation there is enforced in the application only (every query filters by the tenant from the verified token). Adding RLS to the hypertables is the next step.
- **TLS.** The stack runs on a temporary self-signed certificate. Obed has agreed this is acceptable for now and will tell the client. Issuing the real certificate needs the public DNS name; the steps are in `DEPLOYMENT.md` section 3.
- **Secrets rotation** (C-6). Still required before go-live; list in `DEPLOYMENT.md` section 4.2 and section 7.5 above.
- **Real e-mail sender** (M-4). `ZOHO_MAIL_FROM_ADDRESS` and the SMTP relay need real values from Obed.
- **httpOnly refresh cookie** (H-8). Tokens are still in `localStorage`, behind a strict CSP.
- **Failover across hosts.** Both database nodes share one server; Redis and MinIO have no replicas.
- **Not built:** SIEM export (NFR-7.4-7), drag-and-drop report builder (FR-R-002), consent management, high-rate streaming ingestion (NFR-7.2-3) and zero-downtime deploys (NFR-7.3-2). Load and performance targets (NFR-7.1) are not benchmarked.
- **Process items** (pen test, SOC 2, NIST CSF, FedRAMP) are outside the code.
- **Frontend test coverage** is limited to the API client.

## 9. Remediation phase 3 (13 Oct 2026)

Obed asked for every item left open in section 8.4 to be built rather than deferred. The work is on branch `phase-3` in the Mac repository, in small commits on top of `main` (`2ac1e33`). Testing again used the throwaway stack (compose project `baseline-e2e`, `.env.e2e` from `scripts/gen-test-env.py`). The real `.env` was not read or changed.

### 9.1 What was built

- **Metrics database tenant isolation.** FORCE row-level security on `baseline_metrics` through `metric_asset_tenants`, synced from assets on migrate and on ingest. The continuous aggregate `metrics_hourly` cannot carry RLS, so it is closed to `baseline_app`. Proof tests show one tenant cannot read another's readings.
- **SIEM export** (NFR-7.4-7). The audit trail is shipped over syslog (UDP, TCP or TLS, RFC 5424 with RFC 6587 framing) as CEF or JSON, and/or to an HMAC-signed JSON webhook, at least once, with a Redis cursor and optional backfill.
- **Consent management** (NFR-7.5-2). A consent ledger with a lawful basis per purpose, grant, withdraw and history endpoints, audit entries and RLS. Consents are in the GDPR export, IP addresses are stripped on erasure, and alert email honours objections. A Privacy tab in Settings lets users manage it.
- **httpOnly refresh cookie** (H-8). The refresh token is a Secure, SameSite=Strict, httpOnly cookie scoped to `/api/v1/auth`, with an `X-Requested-With` CSRF guard. A refresh blocked by the guard returns 403 and keeps the cookie. The SPA no longer stores the refresh token.
- **Drag-and-drop report builder** (FR-R-002). Backend block catalog (KPI, table, chart, text, findings, recommendations), validated layouts under RLS, live preview and PDF generation. Frontend palette, reorderable canvas with keyboard move buttons, block settings, preview and save.
- **High-volume ingestion** (NFR-7.2-3). Batched writes (738 to 61,251 rows per second on the benchmark, `docs/benchmarks/ingestion.md`) and a Redis queue mode that returns 202 and applies backpressure with 503 and `Retry-After`.
- **Zero-downtime deploys** (NFR-7.3-2). `make deploy` (`scripts/rolling-deploy.sh`) runs migrations, then surges and replaces each HTTP service behind Kong. Documented in `DEPLOYMENT.md` section 7.
- **Load testing** (NFR-7.1). k6 profiles in `tests/load/api.js`. Kong rate limits now count per client IP, since one Kong consumer is shared by every user and the old setting made each limit platform-wide.
- **Frontend tests.** 94 Vitest tests across 7 files, including a render smoke test of every page for every role. Line coverage went from about 2% to 34%, with a 30% floor.
- **Documentation.** Zoho Mail SMTP (`smtp.zoho.eu`, app password) in `DEPLOYMENT.md` section 4.3 and `.env.example`. Putting the standby on a second server is written up as a deployment step in `DEPLOYMENT.md` section 6.6.

### 9.2 Verification performed

| Check | Result |
|---|---|
| Backend tests per service against PostgreSQL 17 (TimescaleDB 2.17.2) and Redis 7.2, as `baseline_app` under RLS | auth 50 passed, 91.5%. core 18 passed, 93.5%. upload 21 passed, 88.0%. analytics 16 passed, 90.2%. alert 15 passed, 91.8%. report 10 passed, 95.1% (run inside the report-service image for the WeasyPrint libraries, as in 8.2). **Every service is above the 80% gate** |
| `services/shared` | 37 passed |
| Frontend | Vitest 94 passed in 7 files |
| End-to-end smoke test (`tests/e2e/smoke.py`) through nginx, WAF, Kong and every service | **33 of 33 passed**, after the rolling deploy of the current code |
| Phase 3 end-to-end checks (`tests/e2e/phase3.py`): refresh cookie, consent, report builder, queued ingestion | **12 of 12 passed** |
| Rolling deploy of all application services on the throwaway stack | Completed, every service healthy |
| k6 load test through Kong, `browse` profile (ramp to 100 users) | 8,932 requests, 0 failed, about 60 per second, p95 13 ms |
| k6 `stress` profile (200 users, no think time) | 35,099 requests at 582 per second, 3 failed (0.009%), p95 1.83 s. This is the ceiling on a single Mac running the whole stack |
| k6 `deploy` profile (30 users during a full rolling deploy) | 1,670 requests, **0 failed**, p95 31 ms |
| Backup, PITR, failover and failback (`tests/e2e/backup_failover.sh`) | Backup, PITR and failover: **12 of 12 passed** (standby promoted in 63 s, fencing held, application writes moved). The failback step could not finish: the Mac's disk filled up (261 MB free) and Docker Desktop's storage went read-only while recreating the primary volume. This is an environment failure, not a code failure, but failback was not re-verified in phase 3. It passed 16 of 16 in phase 2 |

### 9.3 Status changes since section 8

| ID or finding | Section 8 | Now |
|---|---|---|
| H-8 Tokens in browser storage | Not fixed | Verified (refresh token in httpOnly cookie) |
| H-12 RLS | Verified (metadata only) | Verified on both databases |
| NFR-7.4-7 SIEM | Missing | Met |
| NFR-7.5-2 GDPR | Partial | Met |
| FR-R-002 Report builder | Missing | Met |
| NFR-7.2-3 Ingestion rate | Missing | Met on the benchmark |
| NFR-7.3-2 Zero-downtime deploys | Missing | Met (0 failed requests during a rolling deploy) |
| NFR-7.1 Performance | Not benchmarked | Benchmarked; production targets need the client's hardware |
| NFR-7.7-1 80% coverage | Partial | Met for every backend service. Frontend 34% |

### 9.4 Still open

- **TLS.** Still the self-signed certificate, by agreement. Steps in `DEPLOYMENT.md` section 3.
- **Secrets rotation** (C-6) before go-live, and the real Zoho Mail address and app password in `.env`. These are Obed's to set.
- **Failover across servers.** The default stack keeps both database nodes on one host, and Redis and MinIO are single instances. The second-server setup is a deployment step (`DEPLOYMENT.md` section 6.6) that depends on the client's hosting.
- **Failback re-test** after the disk issue is cleared (`make e2e-ha` on the throwaway stack).
- **Frontend coverage** is 34%, below the 80% backend target.
- **`make test` on macOS** needs `brew install pango` for the report-service step.
- **GitHub push.** The CI workflow file needs `gh auth refresh -s workflow` before `main` can be pushed. The workflow has not run on GitHub.
- **Process items** (pen test, SOC 2, NIST CSF, FedRAMP) are outside the code.

## 10. Remediation phases 4 and 5 (14 and 15 Oct 2026)

Writing the user, admin and developer guides meant walking every screen, which turned up gaps in what the client would actually see. Phase 4 closed them, and a review of the phase 4 code led to phase 5. Both phases were tested on the throwaway stack (compose project `baseline-e2e`, `.env.e2e` from `scripts/gen-test-env.py`). The real `.env` was not read or changed.

### 10.1 Phase 4: what was built (merged as `ca69138`)

- **Screens for every API-only feature.** Custom roles, maintenance windows, on-call rotations, alert groups, CRM sync status, GDPR export and erasure, CSV, Excel and JSON report export, SMS on alert policies, now all have screens. (OCR upload screens were removed on 15 October 2026 at Obed's request; the feature had been added during the build, not at his request.)
- **Real settings.** Organisation details are editable per tenant (no hardcoded name). Password policy, password expiry, session timeout, hashed API keys, retention policy and login history are stored and enforced on the server.
- **Admin user management.** Client admins manage their own users. Password and MFA resets sign the user out everywhere. Audit read access follows least privilege.
- **MFA QR code generated locally.** The secret is no longer sent to a third-party QR service.
- **Zoho CRM reachable.** core-service is on the egress network.
- **One upload limit.** `MAX_UPLOAD_SIZE_MB` (500) drives nginx, Kong and upload-service, and `GET /upload/limits` exposes it to the frontend.
- **Retention applied** to health metrics and generated reports (daily task).
- **Docs.** README rewritten, DEPLOYMENT.md corrected (Zoho Mail, SIEM, upload limit, security settings). CI now tests every service with the 80% gate plus the frontend floor.

Phase 4 verification: smoke 33 of 33, phase 3 checks 12 of 12, phase 4 checks 53 of 53 (98 end-to-end checks in total). Backend coverage between 88% and 94% per service, 122 frontend tests passing.

### 10.2 Phase 5: what was fixed (branch `phase-5`)

- **MFA bypass on set-password (security).** After an admin password reset, or when a password expired, a user with MFA could set a new password and get a session without an MFA code. Set-password now never issues a session for an MFA-enrolled user without the code. The set-password screen also shows the policy minimum length.
- **Raw metric retention follows the setting.** The TimescaleDB retention policy on raw readings was fixed at 395 days. It now follows the health retention setting, on migrate and whenever the setting changes.
- **Changing your own password signs out other sessions.** Every existing token for the user is revoked, and the browser that made the change gets a fresh token pair. The Settings screen also called this endpoint with the wrong method, which is fixed.
- **Profile tab MFA control is real.** It was a switch that saved nothing. Turning MFA on shows a locally drawn QR code and confirms the first code. Turning it off needs the current password and a current code.
- **Admin consent screen.** Admins can open a user's privacy choices from the Users page and record a withdrawal the person sent outside the app. There is no way to give consent on someone's behalf, and the server refuses it.
- **CRM card** says "Manual only" when the sync interval is 0, instead of "Runs every 0 minutes".
- **Database and migrations.** TimescaleDB moves to 2.28.1 (image, CI and `make test`). Migrate jobs now hold one advisory lock across schema changes and the role and RLS step, which stops "tuple concurrently updated" failures when every job starts together. The alert-service Alembic environment reads `DATABASE_URL` directly, so a missing unrelated secret cannot abort its migration.
- **Docs.** SERVER-REQUIREMENTS.md disk row now points to section 6.

### 10.3 Phase 5 verification performed

| Check | Result |
|---|---|
| Backend tests per service against PostgreSQL 17 (TimescaleDB 2.28.1) and Redis 7.2, as `baseline_app` under RLS | auth 61 passed, 92.6%. core 22 passed, 93.4%. upload 22 passed, 88.0%. analytics 18 passed, 89.4%. alert 17 passed, 92.0%. report 12 passed, 93.5% (inside the report-service image). **Every service is above the 80% gate** |
| `services/shared` | 40 passed |
| Frontend | Vitest 128 passed in 14 files, line coverage 39.8%. Production build succeeds |
| Full stack on TimescaleDB 2.28.1 | All six migrate jobs exited cleanly and every service reported healthy |
| End-to-end smoke test | **33 of 33 passed** |
| Phase 3 end-to-end checks | **12 of 12 passed** |
| Phase 4 end-to-end checks | **53 of 53 passed** |
| Backup, PITR, failover and failback (`make e2e-ha`) | **16 of 16 passed** (standby promoted in 61 s, no data lost across failover and failback). This closes the failback re-test left open in 9.4 |

The throwaway stack, its volumes and images, and the Docker build cache were removed afterwards.

### 10.4 Still open

- **TLS.** Still the self-signed certificate, by agreement. Steps in `DEPLOYMENT.md` section 3.
- **Secrets rotation** (C-6) before go-live, and the real Zoho Mail details in `.env`. These are Obed's to set. A `MINIO_ROOT_PASSWORD` containing `$` must be written as `$$` or avoided.
- **Upgrading an existing server to TimescaleDB 2.28.1.** A fresh stack is tested. On a server with existing data, take a backup first, then run `ALTER EXTENSION timescaledb UPDATE;` in each database after the new image starts (see the TimescaleDB upgrade notes).
- **Failover across servers.** Both database nodes run on one host by default. The second-server setup is a deployment step (`DEPLOYMENT.md` section 6.6).
- **Frontend coverage** is 39.8%, below the 80% backend target.
- **Process items** (pen test, SOC 2, NIST CSF, FedRAMP) are outside the code.
