import time
from typing import Dict
from fastapi import Depends, Header, Request, status
from app.core.config import settings
from app.core.errors import DomainError
from app.core.security import decode_jwt_token


class RateLimiter:
    def __init__(self) -> None:
        self._buckets: Dict[str, list[float]] = {}

    def check(self, client_key: str, limit_per_minute: int = settings.rate_limit_per_minute) -> None:
        now = time.time()
        window_start = now - 60.0
        timestamps = [t for t in self._buckets.get(client_key, []) if t > window_start]
        if len(timestamps) >= limit_per_minute:
            raise DomainError(
                message="Rate limit exceeded. Please slow down.",
                code="RATE_LIMIT_EXCEEDED",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        timestamps.append(now)
        self._buckets[client_key] = timestamps


rate_limiter = RateLimiter()


def get_current_actor(authorization: str = Header(default="")) -> Dict[str, any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise DomainError(
            message="Missing or invalid Authorization Bearer header.",
            code="UNAUTHORIZED",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    token = authorization.split(" ", 1)[1].strip()
    payload = decode_jwt_token(token)
    if payload.get("type") != "access":
        raise DomainError("Access token required", code="INVALID_TOKEN_TYPE", status_code=status.HTTP_401_UNAUTHORIZED)
    return {
        "user_id": int(payload["sub"]),
        "role": payload["role"],
    }


def require_customer(actor: Dict[str, any] = Depends(get_current_actor)) -> Dict[str, any]:
    if actor["role"] not in ("customer", "vendor", "admin"):
        raise DomainError("Customer access required", code="FORBIDDEN", status_code=status.HTTP_403_FORBIDDEN)
    return actor


def require_vendor(actor: Dict[str, any] = Depends(get_current_actor)) -> Dict[str, any]:
    if actor["role"] not in ("vendor", "admin"):
        raise DomainError("Vendor role required", code="FORBIDDEN_ROLE", status_code=status.HTTP_403_FORBIDDEN)
    return actor


def require_admin(actor: Dict[str, any] = Depends(get_current_actor)) -> Dict[str, any]:
    if actor["role"] != "admin":
        raise DomainError("Administrator role required", code="FORBIDDEN_ADMIN", status_code=status.HTTP_403_FORBIDDEN)
    return actor


def require_internal_service(x_internal_token: str = Header(default="")) -> bool:
    if x_internal_token != settings.internal_service_token:
        raise DomainError(
            message="Protected internal operational endpoint requires valid X-Internal-Token.",
            code="FORBIDDEN_INTERNAL",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return True
