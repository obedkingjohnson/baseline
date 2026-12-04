# ============================================================================
# Baseline  -  Filebeat Log Shipper
# Ships Docker container logs to Elasticsearch.
# ============================================================================
FROM docker.elastic.co/beats/filebeat:8.12.0

LABEL maintainer="Baseline DevOps"
LABEL description="Filebeat log shipper for Docker container logs"

# Switch to root to copy config and set permissions
USER root

# Copy Filebeat configuration
COPY filebeat/filebeat.yml /usr/share/filebeat/filebeat.yml

# Set proper permissions (filebeat user needs read access)
RUN chmod go-w /usr/share/filebeat/filebeat.yml \
    && chown root:filebeat /usr/share/filebeat/filebeat.yml

# Create data directory for filebeat registry
RUN mkdir -p /usr/share/filebeat/data /usr/share/filebeat/logs \
    && chown -R root:filebeat /usr/share/filebeat/data

# Healthcheck  -  check if filebeat process is running
HEALTHCHECK --interval=60s --timeout=10s --start-period=30s --retries=3 \
    CMD pgrep filebeat > /dev/null || exit 1

# Run as root (required for Docker socket access)
ENTRYPOINT ["/usr/share/filebeat/filebeat"]
# No "-e": it forces logs to stderr (the Docker log Filebeat reads), which
# caused a feedback loop. Own logs go to /usr/share/filebeat/logs instead.
CMD ["-c", "/usr/share/filebeat/filebeat.yml"]