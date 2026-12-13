from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import time

from .config import Settings


@dataclass(frozen=True)
class Principal:
    user_id: str
    device_id: str


class AuthenticationError(ValueError):
    pass


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _signing_key(settings: Settings) -> bytes:
    secret = settings.jwt_secret or settings.api_key
    if not secret:
        raise AuthenticationError("Token signing is not configured")
    return secret.encode("utf-8")


def issue_token(api_key: str, device_id: str, settings: Settings) -> tuple[str, int]:
    if not settings.api_key or not hmac.compare_digest(api_key, settings.api_key):
        raise AuthenticationError("Invalid API key")
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", device_id):
        raise AuthenticationError("Invalid device_id")

    now = int(time.time())
    lifetime = max(60, min(settings.token_ttl_seconds, 86400))
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": "local",
        "device_id": device_id,
        "iat": now,
        "exp": now + lifetime,
    }
    encoded = _b64encode(json.dumps(header, separators=(",", ":")).encode())
    encoded += "." + _b64encode(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(_signing_key(settings), encoded.encode("ascii"), hashlib.sha256).digest()
    return encoded + "." + _b64encode(signature), lifetime


def verify_token(token: str, settings: Settings) -> Principal:
    if not token or len(token) > 8192:
        raise AuthenticationError("Invalid token")
    try:
        header_part, payload_part, signature_part = token.split(".")
        signing_input = header_part + "." + payload_part
        header = json.loads(_b64decode(header_part))
        payload = json.loads(_b64decode(payload_part))
        if header != {"alg": "HS256", "typ": "JWT"}:
            raise AuthenticationError("Unsupported token")
        expected = hmac.new(
            _signing_key(settings), signing_input.encode("ascii"), hashlib.sha256
        ).digest()
        supplied = _b64decode(signature_part)
        if not hmac.compare_digest(expected, supplied):
            raise AuthenticationError("Invalid token signature")
        if int(payload["exp"]) <= int(time.time()):
            raise AuthenticationError("Token expired")
        user_id = payload["sub"]
        device_id = payload["device_id"]
        if not isinstance(user_id, str) or not isinstance(device_id, str):
            raise AuthenticationError("Invalid token claims")
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", device_id):
            raise AuthenticationError("Invalid device_id")
        return Principal(user_id=user_id, device_id=device_id)
    except AuthenticationError:
        raise
    except Exception as exc:
        raise AuthenticationError("Invalid token") from exc


def authenticate_bearer(
    authorization: str | None, settings: Settings, device_id: str | None = None
) -> Principal:
    if not settings.api_key:
        return Principal(user_id="local", device_id=device_id or "local")
    if not authorization:
        raise AuthenticationError("Missing bearer token")
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer":
        raise AuthenticationError("Missing bearer token")
    token = token.strip()
    if hmac.compare_digest(token, settings.api_key):
        return Principal(user_id="local", device_id=device_id or "local")
    return verify_token(token, settings)


def authenticate_websocket(token: str | None, device_id: str | None, settings: Settings) -> Principal:
    if not settings.api_key:
        return Principal(user_id="local", device_id=device_id or "local")
    if not token:
        raise AuthenticationError("Missing WebSocket token")
    # The installation-wide API key is accepted over HTTP only. Never put it in a
    # WebSocket URL where reverse proxies and access logs may record it.
    principal = verify_token(token, settings)
    if device_id and device_id != principal.device_id:
        raise AuthenticationError("device_id does not match token")
    return principal
