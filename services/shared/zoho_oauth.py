"""Zoho OAuth access tokens for server-to-server calls.

Zoho access tokens last one hour, so a static ZOHO_ACCESS_TOKEN stops
working soon after deploy. With ZOHO_CLIENT_ID, ZOHO_CLIENT_SECRET and
ZOHO_REFRESH_TOKEN set (a Self Client in the Zoho API console), a fresh
access token is minted from the refresh token and cached until a minute
before it expires. A static token is only used when no refresh token is set.
"""

from __future__ import annotations

import time
from typing import Dict, Tuple

import httpx

_cache: Dict[Tuple[str, str], Tuple[str, float]] = {}


class ZohoAuthError(RuntimeError):
    pass


def refresh_configured(client_id: str, client_secret: str, refresh_token: str) -> bool:
    return bool(client_id and client_secret and refresh_token)


async def access_token(http: httpx.AsyncClient, *, accounts_url: str, client_id: str,
                       client_secret: str, refresh_token: str, static_token: str = "") -> str:
    if refresh_configured(client_id, client_secret, refresh_token):
        key = (accounts_url, client_id)
        hit = _cache.get(key)
        if hit and hit[1] > time.time():
            return hit[0]
        r = await http.post(f"{accounts_url.rstrip('/')}/oauth/v2/token", data={
            "grant_type": "refresh_token", "refresh_token": refresh_token,
            "client_id": client_id, "client_secret": client_secret})
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        token = body.get("access_token") if r.status_code == 200 else None
        if not token:
            raise ZohoAuthError(f"Zoho token refresh failed (HTTP {r.status_code}"
                                f"{', ' + str(body.get('error')) if body.get('error') else ''})")
        _cache[key] = (token, time.time() + max(int(body.get("expires_in") or 3600) - 60, 60))
        return token
    if static_token:
        return static_token
    raise ZohoAuthError("Zoho credentials are not configured")


def clear_cache() -> None:
    _cache.clear()
