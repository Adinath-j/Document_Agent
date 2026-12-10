"""Local password hashing, JWT token signing/verification, and Supabase auth reachability check."""

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from pathlib import Path
from typing import Any, Dict, Optional

import httpx

from app.config import BASE_DIR, get_settings

logger = logging.getLogger(__name__)

_SECRET_FILE = BASE_DIR / ".local_auth_secret"
_LOCAL_ISSUER = "finresearch-local"
_PBKDF2_ITERATIONS = 200_000
_PROBE_CACHE: Dict[str, Any] = {"url": None, "checked_at": 0.0, "available": False}


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _get_local_auth_secret() -> str:
    settings = get_settings()
    if settings.local_auth_secret:
        return settings.local_auth_secret
    try:
        if _SECRET_FILE.is_file():
            stored = _SECRET_FILE.read_text(encoding="utf-8").strip()
            if len(stored) >= 32:
                return stored
        generated = secrets.token_hex(32)
        _SECRET_FILE.write_text(generated, encoding="utf-8")
        return generated
    except OSError:
        return hashlib.sha256(str(BASE_DIR).encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("ascii"),
        _PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iter_str, salt, expected = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("ascii"),
            iterations,
        ).hex()
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_local_access_token(
    user: Dict[str, Any],
    expires_in_seconds: int = 7 * 24 * 3600,
) -> tuple[str, int]:
    now = int(time.time())
    exp = now + expires_in_seconds
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user["user_id"],
        "email": user["email"],
        "name": user.get("full_name") or user["email"].split("@")[0],
        "iss": _LOCAL_ISSUER,
        "iat": now,
        "exp": exp,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    secret = _get_local_auth_secret().encode("utf-8")
    sig_b64 = _b64url_encode(hmac.new(secret, signing_input, hashlib.sha256).digest())
    return f"{header_b64}.{payload_b64}.{sig_b64}", exp


def verify_local_access_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        if header.get("alg") != "HS256":
            return None

        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        secret = _get_local_auth_secret().encode("utf-8")
        expected_sig = _b64url_encode(hmac.new(secret, signing_input, hashlib.sha256).digest())
        if not hmac.compare_digest(sig_b64, expected_sig):
            return None

        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if payload.get("iss") != _LOCAL_ISSUER:
            return None
        if int(payload.get("exp", 0)) <= int(time.time()):
            return None
        user_id = payload.get("sub")
        if not user_id:
            return None

        return {
            "id": user_id,
            "email": payload.get("email"),
            "user_metadata": {
                "full_name": payload.get("name"),
            },
            "auth_provider": "local",
        }
    except Exception:
        return None


async def is_supabase_auth_reachable() -> bool:
    settings = get_settings()
    if (settings.auth_mode or "auto").lower() == "local":
        return False
    if not settings.supabase_url or not settings.supabase_key:
        return False

    base_url = settings.supabase_url.rstrip("/")
    now = time.time()
    if (
        _PROBE_CACHE["url"] == base_url
        and (now - _PROBE_CACHE["checked_at"]) < 45.0
    ):
        return bool(_PROBE_CACHE["available"])

    available = False
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            resp = await client.get(
                f"{base_url}/auth/v1/health",
                headers={"apikey": settings.supabase_key},
            )
            available = resp.status_code < 500
    except Exception as exc:
        logger.debug("Supabase auth probe failed: %s", exc)
        available = False

    _PROBE_CACHE["url"] = base_url
    _PROBE_CACHE["checked_at"] = now
    _PROBE_CACHE["available"] = available
    return available
