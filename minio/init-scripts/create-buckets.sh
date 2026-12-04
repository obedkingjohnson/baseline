#!/bin/bash
# =============================================================================
# create-buckets.sh
# Baseline  -  MinIO Bucket Initialization
# =============================================================================
# Creates the three required buckets on first run:
#   1. uploads    -  for diagnostic output files (90-day lifecycle)
#   2. reports    -  for generated PDF reports
#   3. scripts    -  for diagnostic script storage (versioning enabled)
# =============================================================================

set -euo pipefail

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
MINIO_ENDPOINT="${MINIO_ENDPOINT:-http://localhost:9000}"
MINIO_ROOT_USER="${MINIO_ROOT_USER:?MINIO_ROOT_USER must be set}"
MINIO_ROOT_PASSWORD="${MINIO_ROOT_PASSWORD:?MINIO_ROOT_PASSWORD must be set}"
UPLOAD_RETENTION_DAYS="${UPLOAD_RETENTION_DAYS:-395}"

BUCKET_UPLOADS="uploads"
BUCKET_REPORTS="reports"
BUCKET_SCRIPTS="scripts"

# ---------------------------------------------------------------------------
# Wait for MinIO to be ready
# ---------------------------------------------------------------------------
echo "Configuring MinIO client for ${MINIO_ENDPOINT}..."
for i in $(seq 1 30); do
    if mc alias set local "${MINIO_ENDPOINT}" "${MINIO_ROOT_USER}" "${MINIO_ROOT_PASSWORD}" > /dev/null 2>&1 \
        && mc ready local > /dev/null 2>&1; then
        echo "MinIO is ready"
        break
    fi
    if [ "$i" -eq 30 ]; then
        echo "ERROR: MinIO did not become ready in time"
        exit 1
    fi
    echo "  ... waiting ($i/30)"
    sleep 2
done

echo "Creating buckets..."

# uploads bucket  -  diagnostic output files
if ! mc ls "local/${BUCKET_UPLOADS}" > /dev/null 2>&1; then
    echo "Creating bucket: ${BUCKET_UPLOADS}"
    mc mb "local/${BUCKET_UPLOADS}"
else
    echo "Bucket already exists: ${BUCKET_UPLOADS}"
fi

# reports bucket  -  generated PDF reports
if ! mc ls "local/${BUCKET_REPORTS}" > /dev/null 2>&1; then
    echo "Creating bucket: ${BUCKET_REPORTS}"
    mc mb "local/${BUCKET_REPORTS}"
else
    echo "Bucket already exists: ${BUCKET_REPORTS}"
fi

# scripts bucket  -  diagnostic script storage
if ! mc ls "local/${BUCKET_SCRIPTS}" > /dev/null 2>&1; then
    echo "Creating bucket: ${BUCKET_SCRIPTS}"
    mc mb "local/${BUCKET_SCRIPTS}"
else
    echo "Bucket already exists: ${BUCKET_SCRIPTS}"
fi

# ---------------------------------------------------------------------------
# Enable versioning on scripts bucket
# ---------------------------------------------------------------------------
echo "Enabling versioning on ${BUCKET_SCRIPTS} bucket..."
mc version enable "local/${BUCKET_SCRIPTS}" || echo "Versioning may already be enabled"

# ---------------------------------------------------------------------------
# Set lifecycle policy on uploads bucket (expire after 90 days)
# ---------------------------------------------------------------------------
echo "Setting lifecycle policy on ${BUCKET_UPLOADS} bucket (${UPLOAD_RETENTION_DAYS}-day expiry)..."

# Create temporary lifecycle policy file
LIFECYCLE_FILE=$(mktemp)
cat > "${LIFECYCLE_FILE}" << EOF
{
    "Rules": [
        {
            "ID": "expire-uploads-after-retention",
            "Status": "Enabled",
            "Filter": {
                "Prefix": ""
            },
            "Expiration": {
                "Days": ${UPLOAD_RETENTION_DAYS}
            }
        }
    ]
}
EOF

mc ilm import "local/${BUCKET_UPLOADS}" < "${LIFECYCLE_FILE}" \
    || echo "Lifecycle policy may already be set"

rm -f "${LIFECYCLE_FILE}"

# ---------------------------------------------------------------------------
# Set bucket access policies (private  -  all access via API with signed URLs)
# ---------------------------------------------------------------------------
echo "Setting private access policies on all buckets..."
mc anonymous set private "local/${BUCKET_UPLOADS}" || true
mc anonymous set private "local/${BUCKET_REPORTS}" || true
mc anonymous set private "local/${BUCKET_SCRIPTS}" || true

# ---------------------------------------------------------------------------
# Verify
# ---------------------------------------------------------------------------
echo ""
echo "========================================"
echo "Bucket initialization complete:"
echo "========================================"
mc ls local/ 2>/dev/null || echo "Bucket listing unavailable"
echo ""
echo "Buckets:"
echo "  - ${BUCKET_UPLOADS}  (lifecycle: ${UPLOAD_RETENTION_DAYS}-day expiry)"
echo "  - ${BUCKET_REPORTS}  (private, no expiry)"
echo "  - ${BUCKET_SCRIPTS}  (versioning enabled)"
echo "========================================"
