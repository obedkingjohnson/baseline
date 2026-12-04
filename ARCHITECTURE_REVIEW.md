# Baseline architecture review

## Active application architecture

The active Docker Compose stack uses six FastAPI business services:

- auth-service  -  authentication, users, RBAC and central audit ingestion
- core-service  -  clients, business units, system groups, assets, scripts and configuration
- analytics-service  -  health/metric analytics
- upload-service  -  diagnostic output ingestion, parsing, analysis and evidence lifecycle
- alert-service  -  alerts, lifecycle, policies, escalation and notifications
- report-service  -  report orchestration, aggregation, rendering and storage

The report Celery worker and beat are **process roles of report-service**, not separate source-code applications. They deliberately build from the same report-service Dockerfile/image.

## Infrastructure retained

Kong, Nginx, TimescaleDB/PostgreSQL, Redis, MinIO, Prometheus, Grafana, Elasticsearch, Kibana, Filebeat and Certbot remain separate because they provide distinct gateway, persistence, cache/queue, object storage, observability/logging and TLS responsibilities.

## Repository cleanup

The old root `backend/` monolith and root `celery-worker/` / `celery-beat/` Dockerfile directories were legacy remnants and were not referenced by the active Docker Compose stack. They have been removed from this cleaned package. Local/editor/generated content (`.venv`, `.idea`, `.git`, `frontend/node_modules`, `frontend/dist`, `__MACOSX`, `.DS_Store`) is also excluded from the delivery ZIP.

## Reporting correction

Report generation now uses the shared current completed asset analyses as the canonical health source and period-scoped alerts as event evidence. Reports do not independently invent a health score. Executive Summary includes effective estate severity, coverage, asset health, the 16-category view, priority findings, alert lifecycle and recommendations. Compliance, Capacity and Incident templates use report-specific evidence.

`report-service`, `celery-worker`, and `celery-beat` use the same `baseline-report-runtime:latest` image. This prevents the API from being updated while a stale Celery worker continues generating PDFs with old report code.

When report code changes, rebuild/restart all three processes:

```bash
docker compose build report-service celery-worker celery-beat
docker compose up -d report-service celery-worker celery-beat
```

## BRD implementation roadmap still requiring product decisions / later phases

The current architecture supports the core platform, but the BRD contains broader roadmap capabilities that should not be silently treated as complete: richer baseline/deviation analytics, intelligent alert correlation/suppression and maintenance windows, expanded notification integrations, fully configurable custom report builder/export formats, richer scheduled distribution, configurable retention/archival, custom role builder, and external SIEM/integration depth. These should be implemented and accepted as explicit features rather than inferred from the presence of infrastructure containers.
