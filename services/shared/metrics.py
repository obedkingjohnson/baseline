"""Prometheus instrumentation shared by every service.

Exposes ``/metrics`` (request count, latency histogram, in-flight requests)
on the service port. The path is only reachable on the internal Docker
network: nginx and Kong route only ``/api/v1/*``.
"""


def instrument(app, service_name: str) -> None:
    try:
        from prometheus_fastapi_instrumentator import Instrumentator
    except ImportError:  # pragma: no cover - dependency is in every requirements file
        return
    Instrumentator(
        should_group_status_codes=False,
        excluded_handlers=["/health", "/metrics"],
    ).instrument(app).expose(app, include_in_schema=False)
    # Standard metric names (http_requests_total, ...) keep the Grafana
    # dashboards simple; Prometheus adds the service as the job label.
    del service_name
