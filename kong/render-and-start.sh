#!/bin/sh
# Render kong.yml from kong.yml.template at container start, so no secret
# is ever written into the repository. Only the listed variables are
# substituted; values are inserted literally (no shell or regex expansion).
set -eu

TEMPLATE=/kong/templates/kong.yml.template
OUT=/tmp/kong/kong.yml
mkdir -p /tmp/kong

# Upload size limit in MB (shared with nginx and upload-service).
export MAX_UPLOAD_SIZE_MB="${MAX_UPLOAD_SIZE_MB:-500}"
case "$MAX_UPLOAD_SIZE_MB" in
  ''|*[!0-9]*) echo "kong: MAX_UPLOAD_SIZE_MB must be a whole number" >&2; exit 1 ;;
esac

for v in JWT_SECRET_KEY REDIS_PASSWORD PUBLIC_ORIGIN; do
  eval "val=\${$v:-}"
  if [ -z "$val" ]; then
    echo "kong: required variable $v is not set" >&2
    exit 1
  fi
done

awk '
  function subst(line, name,   key, val, out, i) {
    key = "${" name "}"; val = ENVIRON[name]; out = ""
    while ((i = index(line, key)) > 0) {
      out = out substr(line, 1, i - 1) val
      line = substr(line, i + length(key))
    }
    return out line
  }
  { l = $0; l = subst(l, "JWT_SECRET_KEY"); l = subst(l, "REDIS_PASSWORD"); l = subst(l, "PUBLIC_ORIGIN"); l = subst(l, "MAX_UPLOAD_SIZE_MB"); print l }
' "$TEMPLATE" > "$OUT"
chmod 600 "$OUT"

export KONG_DECLARATIVE_CONFIG="$OUT"
exec /docker-entrypoint.sh kong docker-start
