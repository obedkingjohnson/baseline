"""Refresh token in an httpOnly cookie.

Every auth response that issues a refresh token (login, MFA, onboarding,
SSO exchange, refresh) has it moved out of the JSON body into the cookie
``baseline_rt``: HttpOnly (no JavaScript access, so XSS cannot steal it),
Secure, SameSite=Strict and scoped to ``/api/v1/auth``. ``/auth/refresh``
and ``/auth/logout`` read it from there. Requests that rely on the cookie
must send ``X-Requested-With: XMLHttpRequest``, which a cross-site form
cannot set, as a second CSRF guard on top of SameSite.

``AUTH_REFRESH_TOKEN_IN_BODY=true`` keeps the token in the body as well,
for API clients that cannot hold cookies.
"""

from __future__ import annotations

import json
import os

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

COOKIE = "baseline_rt"
PATH = "/api/v1/auth"
CSRF_HEADER = "x-requested-with"


def keep_in_body() -> bool:
    return os.getenv("AUTH_REFRESH_TOKEN_IN_BODY", "").lower() == "true"


def set_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(COOKIE, token, max_age=max_age, path=PATH, secure=True,
                        httponly=True, samesite="strict")


def clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path=PATH, secure=True, httponly=True, samesite="strict")


def from_request(request: Request, body_token: str | None) -> str | None:
    """Body wins (API clients); otherwise the cookie, with the CSRF header."""
    if body_token:
        return body_token
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    if request.headers.get(CSRF_HEADER, "").lower() != "xmlhttprequest":
        # 403, not 401: a blocked cross-site attempt must not clear the
        # cookie (the middleware drops it on 401) and sign the user out.
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail="Missing X-Requested-With header.")
    return token


class RefreshCookieMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, max_age: int):
        super().__init__(app)
        self.max_age = max_age

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if not path.startswith(PATH + "/"):
            return response
        if path.endswith("/logout"):
            clear_cookie(response)
            return response
        if path.endswith("/refresh") and response.status_code == 401:
            clear_cookie(response)
            return response
        if response.status_code != 200 or "application/json" not in response.headers.get("content-type", ""):
            return response
        raw = b"".join([chunk async for chunk in response.body_iterator])
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        token = data.get("refresh_token") if isinstance(data, dict) else None
        headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
        if token and not keep_in_body():
            data["refresh_token"] = None
            raw = json.dumps(data).encode()
        out = Response(raw, status_code=response.status_code, headers=headers,
                       media_type="application/json")
        if token:
            set_cookie(out, token, self.max_age)
        return out
