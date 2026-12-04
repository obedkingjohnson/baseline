"""Best-effort cross-service audit emitter.

Forwards the caller's bearer token to auth-service so audit entries retain the
real user identity. Audit failures never fail the primary business operation.
"""
import logging
from typing import Any
import httpx
from fastapi.encoders import jsonable_encoder

logger = logging.getLogger("baseline.audit-client")

async def emit_audit_event(*, request, auth_service_url: str, action: str,
                           resource_type: str, resource_id: str | None = None,
                           tenant_id: str | None = None,
                           details: dict[str, Any] | None = None) -> None:
    auth = request.headers.get("authorization") if request else None
    if not auth:
        return
    payload = {
        "action": action,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "tenant_id": tenant_id,
        "details": jsonable_encoder(details or {}),
    }
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.post(
                f"{auth_service_url.rstrip('/')}/api/v1/audit/events",
                json=payload,
                headers={"Authorization": auth},
            )
            response.raise_for_status()
    except Exception:
        logger.exception("Could not write audit event %s %s", action, resource_type)
