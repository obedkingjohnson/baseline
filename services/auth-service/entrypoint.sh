#!/bin/sh
set -e
# Schema, the application role and RLS are applied by the auth-migrate job
# (python -m app.migrate) before this container starts.

# Create the first platform administrator when none exists (idempotent).
python -m app.bootstrap

echo "Starting auth-service..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8001 --proxy-headers --forwarded-allow-ips "*"
