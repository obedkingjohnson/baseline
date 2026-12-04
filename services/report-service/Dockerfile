# syntax=docker/dockerfile:1
# report-service: pinned base, no build toolchain, runs as an unprivileged user.
FROM python:3.11.10-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 install -y --no-install-recommends curl \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libgdk-pixbuf-xlib-2.0-0 shared-mime-info fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app

WORKDIR /app

# requirements.lock pins every transitive dependency (generated from
# requirements.txt; see Makefile target "lock").
COPY services/report-service/requirements.lock ./requirements.lock
RUN pip install --no-deps -r requirements.lock

COPY services/shared/ ./services/shared/
COPY services/report-service/app/ ./app/
COPY services/report-service/alembic.ini ./alembic.ini
COPY services/report-service/alembic/ ./alembic/

USER app
EXPOSE 8006

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=5 \
    CMD curl -fsS http://localhost:8006/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8006", "--proxy-headers", "--forwarded-allow-ips", "*"]
