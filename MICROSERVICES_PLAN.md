# Baseline  -  Microservices Architecture Plan

## Service Decomposition (6 Services)

### 1. auth-service (port 8001)
- **Responsibility:** Authentication, MFA/TOTP, RBAC, user management, audit logging
- **Tables:** users, audit_logs
- **Routes:** /api/v1/auth/*, /api/v1/users/*, /api/v1/audit/*
- **Why separate:** Authentication is the most security-critical component. Isolating it means if another service is compromised, auth tokens and passwords remain protected.

### 2. core-service (port 8002)
- **Responsibility:** Client organizations, business units, system groups, assets, scripts, settings
- **Tables:** clients, business_units, system_groups, assets, scripts
- **Routes:** /api/v1/clients/*, /api/v1/assets/*, /api/v1/scripts/*, /api/v1/settings/*
- **Why separate:** Core CRM/asset data changes infrequently but is heavily read. Can scale read replicas independently.

### 3. analytics-service (port 8003)
- **Responsibility:** Health scoring engine, threshold rules, time-series metrics, trends
- **Tables:** health_rules, health_scores
- **Databases:** baseline_metadata (rules) + baseline_metrics hypertable (raw data)
- **Routes:** /api/v1/health/*
- **Why separate:** CPU-intensive scoring work. Can scale workers independently from API traffic.

### 4. upload-service (port 8004)
- **Responsibility:** File upload, validation, metadata extraction, MinIO streaming, async processing queue
- **Tables:** upload_records
- **Routes:** /api/v1/upload/*
- **Why separate:** Handles large file I/O (500MB). Memory-hungry. Isolates upload processing from API latency.

### 5. alert-service (port 8005)
- **Responsibility:** Alert lifecycle, escalation policies, notification delivery (email, WhatsApp, webhook)
- **Tables:** alerts, alert_policies
- **Routes:** /api/v1/alerts/*
- **Why separate:** High-throughput notification delivery. Can burst-scale when many alerts fire simultaneously.

### 6. report-service (port 8006)
- **Responsibility:** Report template management, PDF generation, scheduled report execution
- **Tables:** reports, report_schedules
- **Routes:** /api/v1/reports/*
- **Why separate:** PDF generation is CPU/memory intensive. Scheduling requires Celery Beat. Isolates from real-time API traffic.

## Shared Infrastructure (unchanged)
- Kong API Gateway → routes to all 6 services
- nginx → static files + proxy to Kong
- TimescaleDB → all services connect (different schemas/logical separation)
- Redis → sessions, cache, Celery broker
- MinIO → file storage
- Prometheus + Grafana → monitoring
- ELK → logging

## Inter-Service Communication
- **Synchronous:** httpx async client for service-to-service calls (JWT propagated)
- **Asynchronous:** Redis pub/sub + Celery for event-driven workflows
- **Pattern:** Upload complete → publish event → Analytics picks up and processes

## New Folder Structure
```
services/
├── auth-service/           # Was: backend/app/routers/auth.py + users.py + audit.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── main.py
│       ├── config.py
│       ├── database.py
│       ├── security.py
│       ├── models/
│       ├── schemas/
│       └── routers/
├── core-service/           # Was: backend/app/routers/clients.py + assets.py + scripts.py + settings.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── main.py
│       ├── config.py
│       ├── database.py
│       ├── models/
│       ├── schemas/
│       └── routers/
├── analytics-service/      # Was: backend/app/routers/health_analytics.py + health_engine.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── main.py
│       ├── config.py
│       ├── database.py
│       ├── models/
│       ├── schemas/
│       └── routers/
├── upload-service/         # Was: backend/app/routers/upload.py + upload_service.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── main.py
│       ├── config.py
│       ├── database.py
│       ├── models/
│       ├── schemas/
│       └── routers/
├── alert-service/          # Was: backend/app/routers/alerts.py + alert_service.py + notification_service.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── main.py
│       ├── config.py
│       ├── database.py
│       ├── models/
│       ├── schemas/
│       └── routers/
└── report-service/         # Was: backend/app/routers/reports.py + report_service.py
    ├── Dockerfile
    ├── requirements.txt
    └── app/
        ├── main.py
        ├── config.py
        ├── database.py
        ├── models/
        ├── schemas/
        └── routers/
```

## Kong Route Updates
```
/api/v1/auth/*     → auth-service:8001
/api/v1/users/*    → auth-service:8001
/api/v1/audit/*    → auth-service:8001
/api/v1/clients/*  → core-service:8002
/api/v1/assets/*   → core-service:8002
/api/v1/scripts/*  → core-service:8002
/api/v1/settings/* → core-service:8002
/api/v1/health/*   → analytics-service:8003
/api/v1/upload/*   → upload-service:8004
/api/v1/alerts/*   → alert-service:8005
/api/v1/reports/*  → report-service:8006
```
