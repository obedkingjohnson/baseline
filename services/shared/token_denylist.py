"""Shared access-token denylist (logout revocation) and per-user revocation.

auth-service writes ``<prefix>:<jti>`` into the session Redis on logout.
For "sign this user out everywhere" (admin password or MFA reset, password
change) it writes ``<user_prefix>:<user id>`` holding a Unix time: every
token issued before that moment is rejected. Every service checks both
when validating a token. A deactivated client (client data retention, see
``client_retention``) has ``auth:client_deactivated:<client id>``: every
token carrying that client is rejected until the client is restored. If
Redis is unreachable the check fails closed so a revoked token is never
silently accepted.
"""

import time
from typing import Optional

import redis.asyncio as redis_async

_clients: dict = {}
USER_PREFIX = "auth:user_revoked"
# Kept as long as the longest-lived token can live: the session timeout
# (refresh token lifetime) may be set up to 30 days in Settings > Security.
USER_REVOCATION_TTL = 31 * 24 * 3600


def _client(url: str):
    client = _clients.get(url)
    if client is None:
        client = redis_async.from_url(url, decode_responses=True)
        _clients[url] = client
    return client


async def is_revoked(settings, jti: Optional[str], sub: Optional[str] = None,
                     iat: Optional[float] = None, client_id: Optional[str] = None) -> bool:
    try:
        r = _client(settings.session_redis_url)
        if jti:
            key = f"{getattr(settings, 'token_denylist_prefix', 'auth:denylist')}:{jti}"
            if await r.exists(key):
                return True
        if sub:
            cutoff = await r.get(f"{USER_PREFIX}:{sub}")
            # Equal counts: both values are rounded to milliseconds, so a token
            # minted in the same millisecond as "sign out everywhere" is already issued.
            if cutoff is not None and (iat is None or float(iat) <= float(cutoff)):
                return True
        if client_id:
            from services.shared.client_retention import deactivated_key

            if await r.exists(deactivated_key(str(client_id))):
                return True
        return False
    except Exception:
        return True


async def revoke_user_sessions(redis_client, user_id: str) -> float:
    """Reject every token already issued to this user (all devices).

    Returns the cutoff. A replacement token for the same action must be
    issued strictly after it, or the same millisecond is treated as revoked.
    """
    cutoff = round(time.time(), 3)
    await redis_client.set(f"{USER_PREFIX}:{user_id}", f"{cutoff:.3f}",
                           ex=USER_REVOCATION_TTL)
    return cutoff
