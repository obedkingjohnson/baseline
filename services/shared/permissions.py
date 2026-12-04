"""Granular permissions for custom roles (FR-U-005).

A permission is ``"<resource>:<operation>"``. Operations are ``read``
(GET/HEAD), ``write`` (POST/PUT/PATCH) and ``delete``; either part may be
``*``. The resource is the first path segment after ``/api/v1/``.

A custom role narrows a user's built-in role: the built-in role is still
the ceiling (route-level role checks still apply), and the permission list
decides which resources and operations within that ceiling are allowed.
Tokens without a ``perms`` claim are not restricted further.
"""

from __future__ import annotations

from typing import Iterable, Optional

RESOURCES = ("alerts", "analysis", "assets", "audit", "clients", "health", "reports",
             "scripts", "settings", "system-types", "upload", "users", "gdpr")
OPERATIONS = ("read", "write", "delete")

# Always allowed so a restricted user can still see and manage their own session.
_ALWAYS = ("/api/v1/auth/",)

_METHOD_OP = {"GET": "read", "HEAD": "read", "OPTIONS": "read", "POST": "write", "PUT": "write",
              "PATCH": "write", "DELETE": "delete"}


def valid(perm: str) -> bool:
    if perm.count(":") != 1:
        return False
    res, op = perm.split(":")
    return (res == "*" or res in RESOURCES) and (op == "*" or op in OPERATIONS)


def resource_for(path: str) -> Optional[str]:
    parts = path.split("/")
    # ['', 'api', 'v1', '<resource>', ...]
    return parts[3] if len(parts) > 3 and parts[1] == "api" else None


def allowed(perms: Iterable[str], method: str, path: str) -> bool:
    if any(path.startswith(p) for p in _ALWAYS):
        return True
    res, op = resource_for(path), _METHOD_OP.get(method.upper(), "write")
    if res is None:
        return True
    perms = set(perms)
    return bool({f"{res}:{op}", f"{res}:*", f"*:{op}", "*:*"} & perms)
