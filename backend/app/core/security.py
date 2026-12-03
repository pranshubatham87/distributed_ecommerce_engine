import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Dict, Optional
from app.core.config import settings
from app.core.errors import DomainError, OwnershipViolationError
from fastapi import status


def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt_val = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_val.encode("utf-8"), 120_000)
    return f"{salt_val}${dk.hex()}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if "$" not in hashed_password:
        return False
    salt_val, _ = hashed_password.split("$", 1)
    expected = hash_password(plain_password, salt=salt_val)
    return hmac.compare_digest(expected, hashed_password)


def create_jwt_token(
    subject: int,
    role: str,
    token_type: str = "access",
    expires_in_seconds: Optional[int] = None,
    extra_claims: Optional[Dict[str, Any]] = None,
) -> str:
    now = int(time.time())
    if expires_in_seconds is None:
        expires_in_seconds = (
            settings.access_token_expire_minutes * 60
            if token_type == "access"
            else settings.refresh_token_expire_days * 86400
        )
    header = {"alg": "HS256", "typ": "JWT"}
    payload: Dict[str, Any] = {
        "sub": str(subject),
        "role": role,
        "type": token_type,
        "iat": now,
        "exp": now + expires_in_seconds,
        "jti": secrets.token_hex(8),
    }
    if extra_claims:
        payload.update(extra_claims)

    def _b64(data: Dict[str, Any]) -> str:
        raw = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("utf-8").rstrip("=")

    h_enc = _b64(header)
    p_enc = _b64(payload)
    signing_input = f"{h_enc}.{p_enc}".encode("utf-8")
    sig = hmac.new(settings.secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    s_enc = base64.urlsafe_b64encode(sig).decode("utf-8").rstrip("=")
    return f"{h_enc}.{p_enc}.{s_enc}"


def decode_jwt_token(token: str) -> Dict[str, Any]:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Malformed token")
        h_enc, p_enc, s_enc = parts
        signing_input = f"{h_enc}.{p_enc}".encode("utf-8")
        expected_sig = hmac.new(settings.secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
        expected_s_enc = base64.urlsafe_b64encode(expected_sig).decode("utf-8").rstrip("=")
        if not hmac.compare_digest(s_enc, expected_s_enc):
            raise ValueError("Invalid token signature")
        padding = "=" * (-len(p_enc) % 4)
        payload = json.loads(base64.urlsafe_b64decode(p_enc + padding).decode("utf-8"))
        if payload.get("exp", 0) < int(time.time()):
            raise ValueError("Token has expired")
        return payload
    except Exception as exc:
        raise DomainError(
            message=f"Authentication failed: {exc}",
            code="UNAUTHORIZED",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc


def enforce_ownership(owner_id: int, actor_id: int, actor_role: str, resource: str, resource_id: Any) -> None:
    if actor_role == "admin":
        return
    if int(owner_id) != int(actor_id):
        raise OwnershipViolationError(resource=resource, resource_id=resource_id)
