# Baseline  -  Docker Architecture Specification (SPEC.md)

## 1. Project Overview

Baseline is a self-hosted white-label server health check platform. A licensee runs this Docker project on their own servers and sets the product name, logos, colours, report templates, grades and rulebooks from the interface. See docs/customisation.md and docs/parsers.md.

The stack is six FastAPI services plus the React frontend, with nginx and ModSecurity, Kong, TimescaleDB primary and standby, Redis, MinIO, Prometheus, Grafana and the Elasticsearch stack.

**Project name:** `baseline`  
**Architecture:** Modular monolith (FastAPI) with async workers (Celery), two isolated Docker networks, Kong API Gateway, and full observability stack.

---

## 2. Network Architecture

Two isolated Docker networks:

### `baseline-public`  -  Internet-facing
- Containers: `nginx`, `kong`
- Driver: bridge
- No direct external access except nginx ports 80/443

### `baseline-internal`  -  Backend-only
- Containers: `kong`, `backend`, `timescaledb`, `redis`, `minio`, `celery-worker`, `celery-beat`
- Driver: bridge
- Internal: true (no external traffic)
- Kong bridges both networks (the only dual-homed container)

---

## 3. Container Inventory (22 Services)

### Tier 1: Edge (Public Network)

| # | Name | Image | Ports | Networks |
|---|------|-------|-------|----------|
| 1 | `nginx` | nginx:alpine | 80, 443 | public |
| 2 | `kong` | kong:3.5 | 8000 | public + internal |

### Tier 2: Application (Internal Network)

| # | Name | Image | Ports | Networks |
|---|------|-------|-------|----------|
| 3 | `backend` | Custom FastAPI | None (internal only) | internal |
| 4 | `celery-worker` | Custom Celery | None | internal |
| 5 | `celery-beat` | Custom Celery Beat | None | internal |

### Tier 3: Data (Internal Network)

| # | Name | Image | Ports | Networks |
|---|------|-------|-------|----------|
| 6 | `timescaledb` | timescale/timescaledb:2.14 | 5432→127.0.0.1:5432 | internal |
| 7 | `redis` | redis:7-alpine | 6379→127.0.0.1:6379 | internal |
| 8 | `minio` | minio/minio:RELEASE.2024 | 9000 (internal), 9001→127.0.0.1:9001 | internal |

### Tier 4: Observability (Internal Network, admin access)

| # | Name | Image | Ports | Networks |
|---|------|-------|-------|----------|
| 9 | `prometheus` | prom/prometheus:v2.50 | 9090→127.0.0.1:9090 | internal |
| 10 | `grafana` | grafana/grafana:10.3 | 3000→127.0.0.1:3000 | internal |
| 11 | `elasticsearch` | elasticsearch:8.12 | 9200→127.0.0.1:9200 | internal |
| 12 | `kibana` | kibana:8.12 | 5601→127.0.0.1:5601 | internal |
| 13 | `filebeat` | docker.elastic.co/beats/filebeat:8.12 | None | internal |

### Tier 5: Utilities (Internal Network)

| # | Name | Image | Ports | Networks |
|---|------|-------|-------|----------|
| 14 | `certbot` | certbot/certbot | None | internal |
| 15 | `frontend` | Custom (static) | None | internal (served via nginx) |

---

## 4. Folder Structure

```
baseline/
├── docker-compose.yml                  # Main orchestration
├── .env                                # Environment variables (git-ignored, never committed)
├── Makefile                            # Common commands (up, down, logs, migrate, etc.)
├── nginx/
│   ├── Dockerfile
│   ├── nginx.conf                      # Main nginx config
│   └── ssl/                            # Let's Encrypt certs (mounted volume)
├── kong/
│   └── kong.yml                        # Declarative configuration
├── backend/                            # FastAPI modular monolith
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── pyproject.toml
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/                   # Auto-generated migrations
│   └── app/
│       ├── __init__.py
│       ├── main.py                     # FastAPI app factory
│       ├── config.py                   # Pydantic Settings
│       ├── database.py                 # Async SQLAlchemy engine + session
│       ├── security.py                 # JWT, password hashing, TOTP/MFA
│       ├── models/                     # SQLAlchemy models
│       │   ├── __init__.py
│       │   ├── base.py                 # Base class + tenant mixin
│       │   ├── user.py                 # Users, roles, MFA secrets
│       │   ├── client.py               # Client orgs, business units, system groups
│       │   ├── asset.py                # Systems, system metadata
│       │   ├── health_check.py         # Health check rules, thresholds, scores
│       │   ├── alert.py                # Alerts, alert lifecycle, escalation policies
│       │   ├── script.py               # Diagnostic scripts, versions
│       │   ├── report.py               # Report templates, scheduled reports
│       │   └── audit.py                # Audit log entries
│       ├── schemas/                    # Pydantic request/response models
│       │   ├── __init__.py
│       │   ├── auth.py
│       │   ├── user.py
│       │   ├── client.py
│       │   ├── asset.py
│       │   ├── health.py
│       │   ├── alert.py
│       │   ├── script.py
│       │   ├── upload.py
│       │   ├── report.py
│       │   └── audit.py
│       ├── routers/                    # API endpoint modules
│       │   ├── __init__.py
│       │   ├── auth.py                 # POST /auth/login, /auth/mfa, /auth/refresh
│       │   ├── users.py                # CRUD users, RBAC management
│       │   ├── clients.py              # Client orgs, hierarchy
│       │   ├── assets.py               # Asset inventory, bulk ops
│       │   ├── scripts.py              # Script repository, version control
│       │   ├── upload.py               # File upload, metadata validation
│       │   ├── health_analytics.py     # Health engine, thresholds, scoring
│       │   ├── alerts.py               # Alert CRUD, lifecycle, escalation
│       │   ├── reports.py              # Report generation, scheduling
│       │   ├── audit.py                # Audit log querying
│       │   └── settings.py            # System settings
│       ├── services/                   # Business logic layer
│       │   ├── __init__.py
│       │   ├── auth_service.py
│       │   ├── health_engine.py        # Rule engine + scoring algorithm
│       │   ├── alert_service.py        # Alert lifecycle management
│       │   ├── report_service.py       # PDF generation, scheduling
│       │   ├── upload_service.py       # File processing pipeline
│       │   └── notification_service.py # Email, WhatsApp, webhook delivery
│       ├── utils/
│       │   ├── __init__.py
│       │   ├── dependencies.py         # get_db, get_current_user, require_role
│       │   ├── exceptions.py           # Custom exception classes
│       │   ├── pagination.py           # Cursor/offset pagination helpers
│       │   └── storage.py              # MinIO client wrapper
│       └── tasks/                      # Celery background tasks
│           ├── __init__.py
│           ├── celery_app.py           # Celery app factory
│           ├── upload_tasks.py         # Parse uploaded files, run analysis
│           ├── report_tasks.py         # Generate PDFs, send scheduled reports
│           └── health_tasks.py         # Periodic health recalculation
├── timescaledb/
│   ├── Dockerfile
│   ├── init-scripts/
│   │   ├── 01-init-databases.sql       # Create metadata + metrics DBs
│   │   ├── 02-enable-timescale.sql     # Enable TimescaleDB extension
│   │   ├── 03-create-rls-policies.sql  # Row-level security for tenants
│   │   ├── 04-create-tables.sql        # All table creation
│   │   ├── 05-create-indexes.sql       # Performance indexes
│   │   ├── 06-seed-data.sql            # Default roles, admin user, sample client
│   │   └── 07-create-partitions.sql    # Audit log monthly partitions
│   └── postgresql.conf                 # Optimized PostgreSQL settings
├── redis/
│   └── redis.conf                      # Optimized Redis config
├── minio/
│   └── init-scripts/
│       └── create-buckets.sh           # Create buckets on first run
├── celery-worker/
│   └── Dockerfile                      # Worker image (extends backend)
├── celery-beat/
│   └── Dockerfile                      # Beat scheduler image (extends backend)
├── certbot/
│   └── Dockerfile                      # Cert renewal cron
├── filebeat/
│   ├── Dockerfile
│   └── filebeat.yml                    # Log shipping config
├── prometheus/
│   ├── prometheus.yml                  # Scrape targets
│   └── alerts.yml                      # Alert rules
├── grafana/
│   ├── provisioning/
│   │   ├── datasources/
│   │   │   └── datasource.yml          # Prometheus + Elasticsearch DS
│   │   └── dashboards/
│   │       └── dashboard.yml           # Dashboard auto-loader
│   └── dashboards/
│       └── baseline-overview.json     # Baseline dashboard
├── elasticsearch/
│   └── elasticsearch.yml               # Single-node config
├── kibana/
│   └── kibana.yml                      # Kibana config
└── frontend/                           # YOUR EXISTING FRONTEND CODE GOES HERE
    ├── dist/                           # Built static files (from Vite build)
    └── Dockerfile                      # Static file container (nginx-alpine)
```

---

## 5. Key Interface Contracts

### 5.1 Environment Variables

```
# === Database ===
POSTGRES_USER=baseline_admin
POSTGRES_PASSWORD=<generated>
POSTGRES_DB=baseline_metadata
POSTGRES_HOST=timescaledb
POSTGRES_PORT=5432
METRICS_DB=baseline_metrics
DATABASE_URL=postgresql+asyncpg://baseline_admin:<pass>@timescaledb:5432/baseline_metadata

# === Redis ===
REDIS_HOST=redis
REDIS_PORT=6379
REDIS_URL=redis://redis:6379/0
CELERY_BROKER_URL=redis://redis:6379/1
CELERY_RESULT_BACKEND=redis://redis:6379/2

# === MinIO ===
MINIO_ROOT_USER=minioadmin
MINIO_ROOT_PASSWORD=<generated>
MINIO_HOST=minio
MINIO_PORT=9000
MINIO_BUCKET_UPLOADS=uploads
MINIO_BUCKET_REPORTS=reports
MINIO_BUCKET_SCRIPTS=scripts

# === Security ===
SECRET_KEY=<generated-64-char>
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=7
MFA_TOTP_ISSUER=Baseline
ARGON2_TIME_COST=2
ARGON2_MEMORY_COST=65536

# === API ===
API_HOST=backend
API_PORT=8000
KONG_ADMIN_URL=http://kong:8001

# === Notifications ===
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=noreply@baseline.local
ZOHO_API_KEY=
WEBHOOK_SECRET=<generated>

# === Kong ===
KONG_DATABASE=off
KONG_DECLARATIVE_CONFIG=/kong/declarative/kong.yml
KONG_PROXY_ACCESS_LOG=/dev/stdout
KONG_ADMIN_ACCESS_LOG=/dev/stdout
KONG_PROXY_ERROR_LOG=/dev/stderr
KONG_ADMIN_ERROR_LOG=/dev/stderr

# === Let's Encrypt ===
LETSENCRYPT_EMAIL=admin@baseline.local
DOMAIN_NAME=baseline.local
```

### 5.2 Database Schema  -  Key Tables

**baseline_metadata database:**

| Table | Purpose | Key Columns |
|-------|---------|-------------|
| `users` | User accounts | id, email, hashed_password, full_name, role, client_id, mfa_secret_encrypted, is_active, last_login |
| `clients` | Client organizations | id, name, industry, contact_email, contact_phone, address, is_active |
| `business_units` | Sub-divisions of clients | id, client_id, name, description |
| `system_groups` | Grouped systems | id, business_unit_id, name, system_type |
| `assets` | Monitored systems | id, system_group_id, hostname, ip_address, os_version, system_type, health_score, last_check, status |
| `health_rules` | Threshold configuration | id, client_id, metric_name, warning_threshold, critical_threshold, weight, is_active |
| `health_scores` | Computed scores | id, asset_id, overall_score, cpu_score, memory_score, disk_score, network_score, services_score, computed_at |
| `alerts` | Alert records | id, asset_id, client_id, severity, title, description, status, acknowledged_by, resolved_at, created_at |
| `alert_policies` | Escalation rules | id, client_id, name, severity_filter, escalation_delay_minutes, notify_channels, is_active |
| `scripts` | Diagnostic scripts | id, client_id, name, version, system_type, description, minio_path, checksum, uploaded_by, is_active |
| `reports` | Generated reports | id, client_id, template_type, parameters, status, minio_path, generated_by, generated_at |
| `report_schedules` | Scheduled report jobs | id, client_id, report_template, frequency, recipients, next_run_at, is_active |
| `audit_logs` | Activity audit trail | id, user_id, action, resource_type, resource_id, tenant_id, details, ip_address, created_at |

**baseline_metrics database:**

| Table | Purpose | Key Columns |
|-------|---------|-------------|
| `metrics` | Time-series raw data | time, asset_id, metric_name, value, unit |
| `metric_aggregates` | Hourly rollups | time, asset_id, metric_name, avg_value, min_value, max_value, count |

### 5.3 API Route Structure

```
/api/v1/auth/
  POST /login              # email + password → TOTP challenge or JWT
  POST /mfa                # TOTP code → JWT tokens
  POST /refresh            # refresh token → new access token
  POST /logout             # invalidate tokens

/api/v1/users/
  GET  /                   # list users (RBAC filtered)
  POST /                   # create user
  GET  /{id}               # get user
  PUT  /{id}               # update user
  DELETE /{id}             # deactivate user
  GET  /{id}/permissions   # get permission matrix

/api/v1/clients/
  GET  /                   # list clients
  POST /                   # create client
  GET  /{id}               # get client + hierarchy
  PUT  /{id}               # update client
  DELETE /{id}             # deactivate client
  GET  /{id}/business-units
  GET  /{id}/system-groups
  GET  /{id}/assets

/api/v1/assets/
  GET  /                   # list assets (tenant filtered)
  POST /                   # create asset
  GET  /{id}               # get asset + metadata
  PUT  /{id}               # update asset
  DELETE /{id}             # remove asset
  POST /bulk               # bulk operations
  GET  /{id}/health        # health check history

/api/v1/scripts/
  GET  /                   # list scripts
  POST /                   # upload new script
  GET  /{id}               # get script + versions
  GET  /{id}/download      # download script
  DELETE /{id}             # deprecate script

/api/v1/upload/
  POST /                   # upload file → queue job → job ID
  GET  /status/{job_id}    # check processing status
  GET  /                   # list uploads

/api/v1/health/
  GET  /scores             # aggregate health scores
  GET  /assets/{id}        # per-asset health detail
  GET  /thresholds         # get threshold config
  PUT  /thresholds         # update thresholds
  POST /recalculate        # trigger recalculation

/api/v1/alerts/
  GET  /                   # list alerts (filtered)
  POST /                   # create alert
  GET  /{id}               # get alert + timeline
  PUT  /{id}/acknowledge   # acknowledge
  PUT  /{id}/escalate      # escalate
  PUT  /{id}/resolve       # resolve
  GET  /policies           # escalation policies

/api/v1/reports/
  GET  /templates          # available templates
  POST /generate           # trigger generation
  GET  /                   # list reports
  GET  /{id}/download      # download PDF
  GET  /schedules          # scheduled reports
  POST /schedules          # create schedule

/api/v1/audit/
  GET  /                   # query audit logs
  GET  /export             # export CSV/JSON

/api/v1/settings/
  GET  /profile            # current user profile
  PUT  /profile            # update profile
  GET  /organization       # org settings
  PUT  /organization       # update org
  GET  /notifications      # notification preferences
  PUT  /notifications      # update preferences
  GET  /thresholds         # threshold settings
  PUT  /thresholds         # update thresholds
  GET  /integrations       # integration status
  PUT  /integrations/{name} # update integration
```

### 5.4 Permission Matrix (RBAC)

| Feature | Platform Admin | Client Admin | Operator | Read-Only | Auditor |
|---------|:------------:|:----------:|:--------:|:---------:|:-------:|
| Dashboard | R | R | R | R |  -  |
| Health Analytics | CRUD | R | R | R |  -  |
| Alerts | CRUD | CRUD | CRU | R |  -  |
| Scripts | CRUD | CRUD | CRU | R |  -  |
| Upload | CRUD | CRUD | CRU | R |  -  |
| Clients | CRUD | RU (own) | R (own) | R (own) | R (own) |
| Assets | CRUD | CRUD (own) | CRU (own) | R (own) | R (own) |
| Reports | CRUD | CRUD | CRU | R | R |
| Users | CRUD | CRUD (own) |  -  |  -  |  -  |
| Audit Logs | R | R |  -  |  -  | R |
| Settings | CRUD | RU (own) | RU (profile) | RU (profile) | RU (profile) |

R=Read, C=Create, U=Update, D=Delete

---

## 6. Build Strategy

### Phase 1: Foundation
- docker-compose.yml + networks + volumes
- nginx configuration
- kong declarative configuration
- Database init scripts (timescaledb)
- Redis config
- MinIO bucket creation

### Phase 2: FastAPI Backend
- Dockerfile + requirements
- config.py + database.py + security.py
- All SQLAlchemy models
- All Pydantic schemas
- All service modules
- All API routers
- Celery app + tasks

### Phase 3: Observability
- Prometheus + Grafana config
- Elasticsearch + Kibana config
- Filebeat log shipping
- Celery worker + beat Dockerfiles
- Certbot renewal

### Phase 4: Frontend Integration
- Frontend Dockerfile (static nginx)
- Frontend placement in nginx upstream
- End-to-end docker-compose integration
