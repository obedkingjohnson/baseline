# syntax=docker/dockerfile:1
# =============================================================================
# Baseline: Let's Encrypt certificates (webroot HTTP-01).
# Writes challenges into the shared certbot_www volume (served by nginx at
# /.well-known/acme-challenge/) and certificates into the shared
# letsencrypt volume (mounted read-only by nginx). nginx re-reads the
# certificate on its periodic reload, so no docker socket is needed.
# =============================================================================
FROM alpine:3.20.3

RUN apk add --no-cache certbot bash procps \
    && mkdir -p /etc/letsencrypt /var/lib/letsencrypt /var/www/certbot /var/log/letsencrypt

COPY --chmod=0755 <<'EOF2' /usr/local/bin/entrypoint.sh
#!/bin/bash
set -euo pipefail

: "${DOMAIN_NAME:?DOMAIN_NAME must be set}"
: "${LETSENCRYPT_EMAIL:?LETSENCRYPT_EMAIL must be set}"
STAGING_FLAG=""
if [ "${LETSENCRYPT_STAGING:-false}" = "true" ]; then STAGING_FLAG="--staging"; fi

request() {
  certbot certonly --webroot -w /var/www/certbot \
    --agree-tos --no-eff-email --non-interactive --keep-until-expiring \
    ${STAGING_FLAG} --email "${LETSENCRYPT_EMAIL}" -d "${DOMAIN_NAME}"
}

# Give nginx time to start serving the challenge path.
sleep "${CERTBOT_INITIAL_DELAY:-20}"
if [ ! -f "/etc/letsencrypt/live/${DOMAIN_NAME}/fullchain.pem" ]; then
  echo "[certbot] Requesting the initial certificate for ${DOMAIN_NAME}"
  request || echo "[certbot] Initial request failed; it is retried on the next cycle"
fi

echo "0 */12 * * * certbot renew --quiet --webroot -w /var/www/certbot >> /var/log/letsencrypt/renew.log 2>&1; [ -f /etc/letsencrypt/live/${DOMAIN_NAME}/fullchain.pem ] || certbot certonly --webroot -w /var/www/certbot --agree-tos --no-eff-email --non-interactive ${STAGING_FLAG} --email ${LETSENCRYPT_EMAIL} -d ${DOMAIN_NAME} >> /var/log/letsencrypt/renew.log 2>&1" | crontab -
exec crond -f -l 2
EOF2

HEALTHCHECK --interval=60s --timeout=10s --start-period=60s --retries=3 \
    CMD pgrep -x crond > /dev/null || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
