# syntax=docker/dockerfile:1
# =============================================================================
# Baseline: nginx edge (TLS termination + SPA). The frontend is built
# here from source, so a clean checkout builds without a host-built dist/,
# and every release ships its own assets (no shared volume).
# =============================================================================
FROM node:20.18.0-alpine AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Empty means "same origin": the API is served behind this nginx.
ARG VITE_API_BASE_URL=""
ARG VITE_SSO_BASE_URL=""
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL} VITE_SSO_BASE_URL=${VITE_SSO_BASE_URL}
RUN npm run build

# ModSecurity v3 + OWASP CRS 4.25 LTS on nginx (official CRS image, pinned).
# Only the nginx binary, the ModSecurity connector module and the CRS rule
# set are used; the image's own templated entrypoint is replaced below.
FROM owasp/modsecurity-crs:4.25.2-nginx-alpine-202610051210-lts

USER root
RUN rm -rf /etc/nginx/templates /docker-entrypoint.d/* \
    && rm -f /etc/nginx/conf.d/default.conf \
    && mkdir -p /etc/nginx/ssl /etc/nginx/snippets /var/www/certbot /etc/letsencrypt \
    && chown -R nginx:nginx /var/cache/nginx /var/log/nginx /etc/nginx/ssl /etc/nginx/snippets \
    && touch /var/run/nginx.pid && chown nginx:nginx /var/run/nginx.pid

COPY nginx/nginx.conf /etc/nginx/nginx.conf
COPY nginx/snippets/ /etc/nginx/snippets/
COPY nginx/modsec/ /etc/nginx/modsec/
COPY --chmod=0755 nginx/docker-entrypoint.sh /usr/local/bin/baseline-entrypoint.sh
COPY --from=frontend --chown=nginx:nginx /build/dist/ /usr/share/nginx/html/

EXPOSE 80 443

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://localhost:80/health || exit 1

# The master process binds 80/443 as root and the workers run as "nginx"
# (see "user nginx;" in nginx.conf).
ENTRYPOINT ["/usr/local/bin/baseline-entrypoint.sh"]
