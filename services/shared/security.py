"""
Baseline Shared  -  Security Utilities.

Used by ALL microservices for JWT validation, password hashing, and MFA.
Each service validates JWTs independently using the same secret.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import pyotp
from cryptography.fernet import Fernet
from jose import JWTError, jwt
from passlib.context import CryptContext


# ---------------------------------------------------------------------------
# Argon2id password hashing
# ---------------------------------------------------------------------------
pwd_context = CryptContext(
    schemes=["argon2"],
    deprecated="auto",
    argon2__time_cost=2,
    argon2__memory_cost=65536,
    argon2__parallelism=1,
    argon2__hash_len=32,
    argon2__type="ID",
)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


# ---------------------------------------------------------------------------
# JWT token management
# ---------------------------------------------------------------------------
def create_access_token(
    data: Dict[str, Any],
    secret_key: str,
    algorithm: str = "HS256",
    expires_delta: Optional[timedelta] = None,
    expire_minutes: int = 30,
    issued_at: Optional[float] = None,
) -> str:
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=expire_minutes)
    # Only default to "access" if the caller didn't already set a type  - 
    # previously this unconditionally overwrote any caller-provided type
    # (e.g. initiate_mfa()'s "mfa_challenge"), silently turning every
    # token into a plain access token and breaking any check downstream
    # that verified the type claim (like complete_mfa()'s "Invalid token
    # type" rejection).
    to_encode.setdefault("type", "access")
    # Millisecond precision so a token issued just before a "sign out everywhere"
    # in the same second is still caught by the per-user revocation cutoff.
    to_encode.setdefault("iat", round(issued_at if issued_at is not None else datetime.now(timezone.utc).timestamp(), 3))
    to_encode["exp"] = expire
    return jwt.encode(to_encode, secret_key, algorithm=algorithm)


def create_refresh_token(
    data: Dict[str, Any],
    secret_key: str,
    algorithm: str = "HS256",
    expire_days: int = 7,
    expires_delta: Optional[timedelta] = None,
    issued_at: Optional[float] = None,
) -> str:
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta if expires_delta else timedelta(days=expire_days))
    jti: str = secrets.token_urlsafe(32)
    stamped = round(issued_at if issued_at is not None else now.timestamp(), 3)
    to_encode.update({"exp": expire, "type": "refresh", "jti": jti, "iat": stamped})
    return jwt.encode(to_encode, secret_key, algorithm=algorithm)


def verify_token(token: str, secret_key: str, algorithm: str = "HS256") -> Dict[str, Any]:
    try:
        payload: Dict[str, Any] = jwt.decode(token, secret_key, algorithms=[algorithm])
        return payload
    except jwt.ExpiredSignatureError:
        raise ValueError("Token has expired")
    except JWTError:
        raise ValueError("Invalid token")


# ---------------------------------------------------------------------------
# TOTP / MFA
# ---------------------------------------------------------------------------
def generate_totp_secret() -> str:
    return pyotp.random_base32()


def verify_totp(secret: str, code: str) -> bool:
    totp = pyotp.TOTP(secret)
    return totp.verify(code, valid_window=1)


def generate_mfa_qr_uri(user_email: str, secret: str, issuer: str = "Baseline") -> str:
    totp = pyotp.TOTP(secret)
    return totp.provisioning_uri(name=user_email, issuer_name=issuer)


# ---------------------------------------------------------------------------
# AES-256 encryption for TOTP secrets at rest
# ---------------------------------------------------------------------------
_V2_PREFIX = "v2:"


def _aes_key(master_key: str) -> bytes:
    """32-byte AES key. Accepts a urlsafe-base64 32-byte key, or derives one."""
    try:
        raw = base64.urlsafe_b64decode(master_key + "=" * (-len(master_key) % 4))
        if len(raw) == 32:
            return raw
    except Exception:
        pass
    return hashlib.sha256(master_key.encode("utf-8")).digest()


def encrypt_secret_v2(secret: str, master_key: str) -> str:
    """AES-256-GCM encryption with a random 96-bit nonce."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = secrets.token_bytes(12)
    ct = AESGCM(_aes_key(master_key)).encrypt(nonce, secret.encode("utf-8"), b"totp")
    return _V2_PREFIX + base64.urlsafe_b64encode(nonce + ct).decode("ascii")


def decrypt_secret_v2(token: str, master_key: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    blob = base64.urlsafe_b64decode(token[len(_V2_PREFIX):].encode("ascii"))
    return AESGCM(_aes_key(master_key)).decrypt(blob[:12], blob[12:], b"totp").decode("utf-8")


def is_legacy_encrypted(token: str) -> bool:
    return not token.startswith(_V2_PREFIX)


def _derive_fernet_key(master_key: str) -> bytes:
    digest = hashlib.sha256(master_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def encrypt_totp_secret(secret: str, master_key: str) -> str:
    f = Fernet(_derive_fernet_key(master_key))
    return f.encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_totp_secret(encrypted: str, master_key: str) -> str:
    f = Fernet(_derive_fernet_key(master_key))
    return f.decrypt(encrypted.encode("utf-8")).decode("utf-8")
