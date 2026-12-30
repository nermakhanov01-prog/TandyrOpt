from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from jwt.algorithms import RSAAlgorithm

from app.core.config import Settings, get_settings

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def generate_secure_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_access_token(raw_token: str, pepper: str) -> str:
    digest = hmac.new(
        pepper.encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return digest


def create_staff_jwt(
    *,
    user_id: str,
    tenant_id: str,
    role: str,
    email: str,
    settings: Settings | None = None,
    session_version: int = 0,
    refresh: bool = False,
) -> str:
    cfg = settings or get_settings()
    now = datetime.now(UTC)
    ttl = timedelta(days=cfg.refresh_token_expire_days) if refresh else timedelta(minutes=cfg.access_token_expire_minutes)
    payload = {
        "sub": user_id,
        "tid": tenant_id,
        "role": role,
        "email": email,
        "sv": session_version,
        "type": "staff_refresh" if refresh else "staff_access",
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
        "jti": secrets.token_hex(16),
    }
    return jwt.encode(payload, cfg.secret_key, algorithm="HS256")


def decode_local_staff_jwt(token: str, settings: Settings | None = None, *, refresh: bool = False) -> dict[str, Any]:
    cfg = settings or get_settings()
    payload = jwt.decode(
        token,
        cfg.secret_key,
        algorithms=["HS256"],
        options={"require": ["sub", "tid", "role", "exp"]},
    )
    expected = "staff_refresh" if refresh else "staff_access"
    if payload.get("type", "staff_access") != expected:
        raise jwt.InvalidTokenError("Unexpected token type.")
    return payload


def create_customer_jwt(
    *,
    customer_id: str,
    tenant_id: str,
    token_id: str,
    step_up_until: int | None = None,
    settings: Settings | None = None,
) -> str:
    cfg = settings or get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": customer_id,
        "cid": customer_id,
        "tid": tenant_id,
        "tok": token_id,
        "role": "CUSTOMER",
        "type": "customer_session",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=cfg.customer_session_expire_hours)).timestamp()),
        "jti": secrets.token_hex(16),
    }
    if step_up_until is not None:
        payload["step_up_until"] = step_up_until
    return jwt.encode(payload, cfg.secret_key, algorithm="HS256")


def decode_customer_jwt(token: str, settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    payload = jwt.decode(
        token,
        cfg.secret_key,
        algorithms=["HS256"],
        options={"require": ["sub", "cid", "tid", "tok", "type", "exp"]},
    )
    if payload.get("type") != "customer_session":
        raise jwt.InvalidTokenError("Not a customer session token.")
    return payload


def create_csrf_token(session_subject: str, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    nonce = secrets.token_urlsafe(16)
    sig = hmac.new(
        cfg.csrf_secret.encode("utf-8"),
        f"{session_subject}:{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]
    return f"{nonce}.{sig}"


def verify_csrf_token(token: str, session_subject: str, settings: Settings | None = None) -> bool:
    if not token or "." not in token:
        return False
    nonce, provided_sig = token.split(".", 1)
    cfg = settings or get_settings()
    expected_sig = hmac.new(
        cfg.csrf_secret.encode("utf-8"),
        f"{session_subject}:{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]
    return hmac.compare_digest(provided_sig.encode(), expected_sig.encode())


class ExternalJWKSClient:
    """Verifies RS256 JWTs issued by the existing Auth Service via /.well-known/jwks.json."""

    def __init__(self, jwks_url: str, issuer: str, audience: str, cache_ttl: int = 300) -> None:
        self.jwks_url = jwks_url
        self.issuer = issuer
        self.audience = audience
        self.cache_ttl = cache_ttl
        self._keys_by_kid: dict[str, Any] = {}
        self._fetched_at: float = 0.0

    async def _refresh_keys(self) -> None:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(self.jwks_url)
            resp.raise_for_status()
            data = resp.json()
        keys: dict[str, Any] = {}
        for jwk in data.get("keys", []):
            if jwk.get("kty") == "RSA" and jwk.get("kid"):
                keys[jwk["kid"]] = RSAAlgorithm.from_jwk(jwk)
        self._keys_by_kid = keys
        self._fetched_at = time.monotonic()

    def load_keys_from_jwks(self, jwks_payload: dict[str, Any]) -> None:
        """Allows deterministic key injection in unit tests."""
        keys: dict[str, Any] = {}
        for jwk in jwks_payload.get("keys", []):
            if jwk.get("kty") == "RSA" and jwk.get("kid"):
                keys[jwk["kid"]] = RSAAlgorithm.from_jwk(jwk)
        self._keys_by_kid = keys
        self._fetched_at = time.monotonic()

    async def verify_rs256_token(self, token: str) -> dict[str, Any]:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256":
            raise jwt.InvalidAlgorithmError("Only RS256 tokens are accepted from external Auth Service.")
        kid = header.get("kid")
        if not kid:
            raise jwt.InvalidTokenError("Missing kid header in RS256 token.")

        if (
            kid not in self._keys_by_kid
            or (time.monotonic() - self._fetched_at) > self.cache_ttl
        ):
            await self._refresh_keys()

        public_key = self._keys_by_kid.get(kid)
        if public_key is None:
            raise jwt.InvalidTokenError(f"Unknown signing key id: {kid}")

        return jwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            issuer=self.issuer,
            audience=self.audience,
            options={"require": ["iss", "aud", "exp", "sub", "sid", "jti"]},
        )


_jwks_client: ExternalJWKSClient | None = None


def get_jwks_client() -> ExternalJWKSClient:
    global _jwks_client
    if _jwks_client is None:
        cfg = get_settings()
        _jwks_client = ExternalJWKSClient(
            jwks_url=cfg.auth_service_jwks_url,
            issuer=cfg.auth_service_issuer,
            audience=cfg.auth_service_audience,
            cache_ttl=cfg.jwks_cache_ttl_seconds,
        )
    return _jwks_client
