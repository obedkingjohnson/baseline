"""Service-to-service authentication.

Internal endpoints (routes that only other services call) require the
``X-Internal-Token`` header to match the shared ``INTERNAL_SERVICE_TOKEN``
secret. The check fails closed: when the token is not configured, every
internal call is rejected. Kong does not route these paths publicly, so
this is a second layer behind network isolation.
"""

import hmac
from typing import Dict, Optional

from fastapi import Header, HTTPException, status

INTERNAL_TOKEN_HEADER = "X-Internal-Token"


def internal_headers(settings, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Headers a service sends when calling another service's internal route."""
    headers = {INTERNAL_TOKEN_HEADER: settings.internal_service_token or ""}
    if extra:
        headers.update(extra)
    return headers


def make_internal_auth(settings):
    """Return a FastAPI dependency that enforces the internal token."""

    async def require_internal(
        x_internal_token: Optional[str] = Header(default=None, alias=INTERNAL_TOKEN_HEADER),
    ) -> None:
        expected = settings.internal_service_token or ""
        if not expected or not x_internal_token or not hmac.compare_digest(
            x_internal_token.encode("utf-8"), expected.encode("utf-8")
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Internal service authentication required.",
            )
        from services.shared import rls

        # Authenticated service callers act in the system RLS context.
        rls.set_system_request()

    return require_internal
