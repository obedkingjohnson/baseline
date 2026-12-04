#!/bin/sh
set -e
# Schema, the application role and RLS are applied by the alert-migrate job
# (python -m app.migrate) before this container starts.
exec uvicorn app.main:app --host 0.0.0.0 --port 8005 --proxy-headers --forwarded-allow-ips "*"
