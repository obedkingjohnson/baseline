#!/bin/sh
# Pick the TLS certificate, choose the HSTS policy, start nginx, and reload
# it periodically so a certificate renewed by the certbot container is picked
# up without a restart (certbot cannot signal another container).
set -eu

DOMAIN="${DOMAIN_NAME:?DOMAIN_NAME must be set}"
LE_DIR="${LE_DIR:-/etc/letsencrypt/live/${DOMAIN}}"
SELF_DIR="${SELF_SIGNED_DIR:-/etc/nginx/ssl/selfsigned}"
SNIPPET="${SSL_SNIPPET_PATH:-/etc/nginx/snippets/ssl-certificate.conf}"
HSTS_SNIPPET="${HSTS_SNIPPET_PATH:-/etc/nginx/snippets/hsts.conf}"
# 1 while nginx is serving the temporary self-signed certificate.
USING_SELF_SIGNED=1

# Strict-Transport-Security value.
# Unset means max-age=0. That is required for a self-signed certificate:
# a long max-age makes browsers skip "Proceed anyway" and refuse the site,
# and it is also what clears a policy they already stored.
# After a publicly trusted CA or Let's Encrypt certificate is installed
# and will stay in place, set:
#   HSTS_HEADER=max-age=63072000; includeSubDomains
# A long value is ignored until that certificate is the one nginx serves.
hsts_is_valid() {
  printf '%s' "$1" | grep -Eq '^max-age=[0-9]+(; *[A-Za-z]+)*$'
}

write_snippet() {
  mkdir -p "$(dirname "$SNIPPET")" "$SELF_DIR"
  if [ -s "${LE_DIR}/fullchain.pem" ] && [ -s "${LE_DIR}/privkey.pem" ]; then
    USING_SELF_SIGNED=0
    cat > "${SNIPPET}.new" <<CONF
ssl_certificate ${LE_DIR}/fullchain.pem;
ssl_certificate_key ${LE_DIR}/privkey.pem;
ssl_trusted_certificate ${LE_DIR}/chain.pem;
ssl_stapling on;
ssl_stapling_verify on;
CONF
  else
    USING_SELF_SIGNED=1
    if [ ! -s "${SELF_DIR}/fullchain.pem" ]; then
      openssl req -x509 -nodes -newkey rsa:2048 -days 30 \
        -subj "/CN=${DOMAIN}" \
        -keyout "${SELF_DIR}/privkey.pem" -out "${SELF_DIR}/fullchain.pem" >/dev/null 2>&1
      echo "nginx: no Let's Encrypt certificate for ${DOMAIN} yet; using a temporary self-signed certificate"
    fi
    cat > "${SNIPPET}.new" <<CONF
ssl_certificate ${SELF_DIR}/fullchain.pem;
ssl_certificate_key ${SELF_DIR}/privkey.pem;
CONF
  fi
  mv "${SNIPPET}.new" "${SNIPPET}"
}

write_hsts() {
  value="${HSTS_HEADER:-max-age=0}"
  if ! hsts_is_valid "$value"; then
    echo "nginx: invalid HSTS_HEADER '${value}'. Expected max-age=<seconds> with optional directives such as includeSubDomains." >&2
    return 1
  fi
  age=$(printf '%s\n' "$value" | sed -n 's/^max-age=\([0-9][0-9]*\).*/\1/p')
  if [ "$USING_SELF_SIGNED" = "1" ] && [ "$age" != "0" ]; then
    echo "nginx: HSTS_HEADER '${value}' is ignored while the certificate is self-signed; sending max-age=0. After a CA or Let's Encrypt certificate is installed, set HSTS_HEADER='max-age=63072000; includeSubDomains'." >&2
    value="max-age=0"
  fi
  mkdir -p "$(dirname "$HSTS_SNIPPET")"
  cat > "${HSTS_SNIPPET}.new" <<EOF
# Written by docker-entrypoint.sh. Override with HSTS_HEADER.
# Keep max-age=0 while the certificate is self-signed. Once a CA or
# Let's Encrypt certificate is installed, set:
#   HSTS_HEADER=max-age=63072000; includeSubDomains
add_header Strict-Transport-Security "${value}" always;
EOF
  mv "${HSTS_SNIPPET}.new" "${HSTS_SNIPPET}"
  echo "nginx: Strict-Transport-Security \"${value}\""
}

write_snippet
write_hsts || exit 1

# Tests render the certificate and HSTS snippets without starting nginx.
if [ "${NGINX_RENDER_ONLY:-}" = "1" ]; then
  exit 0
fi

# WAF mode: On (block), DetectionOnly (log only) or Off.
case "${WAF_MODE:-On}" in
  On|DetectionOnly|Off) WAF="${WAF_MODE:-On}" ;;
  *) echo "nginx: invalid WAF_MODE '${WAF_MODE}', expected On, DetectionOnly or Off" >&2; exit 1 ;;
esac
echo "SecRuleEngine ${WAF}" > /etc/nginx/modsec/engine.conf
echo "nginx: WAF mode ${WAF}"

# Upload size limit (MB), shared with Kong and upload-service.
MAX_MB="${MAX_UPLOAD_SIZE_MB:-500}"
case "${MAX_MB}" in
  ''|*[!0-9]*) echo "nginx: MAX_UPLOAD_SIZE_MB must be a whole number of MB" >&2; exit 1 ;;
esac
sed -i "s/client_max_body_size [0-9]*M;/client_max_body_size ${MAX_MB}M;/" /etc/nginx/nginx.conf
echo "nginx: upload limit ${MAX_MB} MB"

(
  while :; do
    sleep "${CERT_RELOAD_INTERVAL:-21600}"
    write_snippet
    write_hsts || echo "nginx: HSTS update skipped"
    nginx -t -q && nginx -s reload || echo "nginx: reload skipped (config test failed)"
  done
) &

exec nginx -g 'daemon off;'
