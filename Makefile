# Baseline: microservices operations
COMPOSE := docker compose

.PHONY: help up down build status logs build-app up-app report-runtime frontend-build lock test e2e backup restore failback e2e-ha deploy disk clean-disk

help:
	@echo "Baseline commands"
	@echo "  make up              Start the complete stack"
	@echo "  make down            Stop the stack"
	@echo "  make build           Build all images"
	@echo "  make build-app       Build application API services"
	@echo "  make up-app          Start application API services"
	@echo "  make report-runtime  Rebuild/restart report API + Celery worker + beat"
	@echo "  make frontend-build  Build the Vite frontend"
	@echo "  make status          Show Baseline containers"
	@echo "  make logs            Follow stack logs"
	@echo "  make deploy          Zero-downtime rolling update (SERVICES=... to limit)"
	@echo "  make disk            Show disk use (host, Docker, backups)"
	@echo "  make clean-disk      Remove build cache and unused image layers (never volumes)"

up:
	$(COMPOSE) up -d

down:
	$(COMPOSE) down

build:
	$(COMPOSE) build

build-app:
	$(COMPOSE) build auth-service core-service analytics-service upload-service alert-service report-service

up-app:
	$(COMPOSE) up -d auth-service core-service analytics-service upload-service alert-service report-service

report-runtime:
	$(COMPOSE) build report-service celery-worker celery-beat
	$(COMPOSE) up -d report-service celery-worker celery-beat

frontend-build:
	cd frontend && npm run build

status:
	docker ps --filter "name=baseline-" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"

logs:
	$(COMPOSE) logs --tail=100 -f

lock:
	docker run --rm -v $(CURDIR)/services:/src -v $(CURDIR)/scripts/lock-requirements.sh:/lock.sh python:3.11.10-slim-bookworm bash /lock.sh

# Backend tests use throwaway PostgreSQL and Redis containers on local ports.
TEST_PG_PW ?= baseline-test-only
test:
	-docker rm -f baseline-test-pg baseline-test-redis >/dev/null 2>&1
	docker run -d --name baseline-test-pg -e POSTGRES_USER=baseline_admin -e POSTGRES_PASSWORD=$(TEST_PG_PW) -e POSTGRES_DB=baseline_metadata -p 127.0.0.1:55432:5432 timescale/timescaledb:2.28.1-pg17
	docker run -d --name baseline-test-redis -p 127.0.0.1:56379:6379 redis:7.2.5-alpine
	sleep 8
	docker exec baseline-test-pg psql -U baseline_admin -d baseline_metadata -c 'CREATE DATABASE baseline_metrics'
	python -m pytest -c pytest.ini services/shared --cov=services/shared
	for s in auth core upload analytics alert report; do (cd services/$$s-service && TEST_DATABASE_URL=postgresql+asyncpg://baseline_admin:$(TEST_PG_PW)@127.0.0.1:55432/baseline_metadata TEST_REDIS_URL=redis://127.0.0.1:56379/0 python -m pytest -c ../../pytest.ini tests --cov=app --cov-config=../../.coveragerc --cov-fail-under=80) || exit 1; done
	cd frontend && npm test
	docker rm -f baseline-test-pg baseline-test-redis

e2e:
	python tests/e2e/smoke.py $(or $(ENV_FILE),.env)

# Re-arm the bootstrap admin so the smoke test can run again on a used stack.
e2e-reset:
	docker exec baseline-timescaledb psql -U $${POSTGRES_USER:-baseline_admin} -d baseline_metadata -c "DELETE FROM users WHERE role = 'PLATFORM_ADMIN'"
	docker restart baseline-auth-service

# --- Backups and failover (see DEPLOYMENT.md) --------------------------------
backup:
	docker exec baseline-pg-backup /bin/sh /ops/backup.sh once
	docker exec baseline-minio-backup /bin/sh /ops/backup-minio.sh once

# make restore BACKUP=latest [TARGET="2026-10-13 20:55:00+00"]
restore:
	scripts/restore-db.sh $(or $(BACKUP),latest) "$(TARGET)"

failback:
	scripts/failback.sh

# Zero-downtime rolling update of the application services (DEPLOYMENT.md section 7)
deploy:
	scripts/rolling-deploy.sh $(SERVICES)

# DESTRUCTIVE: only on a throwaway stack, e.g.
#   make e2e-ha BASELINE_COMPOSE="docker compose -p baseline-e2e --env-file .env.e2e"
e2e-ha:
	BASELINE_COMPOSE="$(BASELINE_COMPOSE)" sh tests/e2e/backup_failover.sh

# --- Disk (ops/DISK RECOVERY.md) ---------------------------------------------
disk:
	df -h /
	docker system df
	docker exec baseline-pg-backup du -sh /backups/base /backups/logical /backups/minio /wal-archive

# Safe after every build: removes build cache and dangling images only.
# Never touches volumes (databases, files, backups).
clean-disk:
	docker builder prune -af
	docker image prune -f
