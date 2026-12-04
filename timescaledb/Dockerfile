# syntax=docker/dockerfile:1
FROM timescale/timescaledb:2.28.1-pg17

LABEL maintainer="Baseline Team <admin@baseline.local>"
LABEL description="TimescaleDB 2.28.1 with PostgreSQL 17 for Baseline"

# Copy initialization scripts
COPY timescaledb/init-scripts/*.sql /docker-entrypoint-initdb.d/

# Copy custom PostgreSQL configuration
COPY timescaledb/postgresql.conf /etc/postgresql/postgresql.conf

COPY timescaledb/init-scripts/*.sh /docker-entrypoint-initdb.d/
COPY timescaledb/bin/ /usr/local/bin/

# Ensure proper permissions for init scripts and helpers
RUN chmod 644 /docker-entrypoint-initdb.d/*.sql \
 && chmod 755 /docker-entrypoint-initdb.d/*.sh /usr/local/bin/baseline-*.sh

# Healthcheck to verify PostgreSQL is ready
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=5 \
    CMD pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" || exit 1

# Primary or replica (BASELINE_PG_ROLE), see bin/baseline-entrypoint.sh
ENTRYPOINT ["/usr/local/bin/baseline-entrypoint.sh"]
