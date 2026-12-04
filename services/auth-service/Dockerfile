# syntax=docker/dockerfile:1
# auth-service: pinned base, no build toolchain, runs as an unprivileged user.
FROM python:3.11.10-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app

WORKDIR /app

# requirements.lock pins every transitive dependency (generated from
# requirements.txt; see Makefile target "lock").
COPY services/auth-service/requirements.lock ./requirements.lock
RUN pip install --no-deps -r requirements.lock

COPY services/shared/ ./services/shared/
COPY services/auth-service/app/ ./app/
COPY services/auth-service/alembic.ini ./alembic.ini
COPY services/auth-service/migrations/ ./migrations/
COPY --chmod=0755 services/auth-service/entrypoint.sh ./entrypoint.sh

USER app
EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=5 \
    CMD curl -fsS http://localhost:8001/health || exit 1

CMD ["./entrypoint.sh"]
