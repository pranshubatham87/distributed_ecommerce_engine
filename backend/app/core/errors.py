from typing import Any, Dict, Optional
from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse


class DomainError(Exception):
    def __init__(
        self,
        message: str,
        code: str = "DOMAIN_ERROR",
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class OptimisticLockConflictError(DomainError):
    def __init__(self, resource: str, resource_id: Any, expected_version: int):
        super().__init__(
            message=f"{resource} {resource_id} was modified by another transaction (expected version {expected_version}). Please refresh and retry.",
            code="OPTIMISTIC_LOCK_CONFLICT",
            status_code=status.HTTP_409_CONFLICT,
            details={"resource": resource, "resource_id": resource_id, "expected_version": expected_version},
        )


class InsufficientStockError(DomainError):
    def __init__(self, product_id: int, requested: int, available: int):
        super().__init__(
            message=f"Insufficient stock for product {product_id}: requested {requested}, available {available}.",
            code="INSUFFICIENT_STOCK",
            status_code=status.HTTP_409_CONFLICT,
            details={"product_id": product_id, "requested": requested, "available": available},
        )


class IdempotencyConflictError(DomainError):
    def __init__(self, idempotency_key: str):
        super().__init__(
            message=f"Idempotency key '{idempotency_key}' was already used with a different request payload.",
            code="IDEMPOTENCY_PAYLOAD_MISMATCH",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            details={"idempotency_key": idempotency_key},
        )


class ShardUnavailableError(DomainError):
    def __init__(self, shard_id: str, reason: str = "Shard primary unreachable"):
        super().__init__(
            message=f"Database shard '{shard_id}' is currently unavailable: {reason}",
            code="SHARD_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            details={"shard_id": shard_id, "reason": reason},
        )


class OwnershipViolationError(DomainError):
    def __init__(self, resource: str, resource_id: Any):
        super().__init__(
            message=f"You do not have permission to access {resource} '{resource_id}'.",
            code="FORBIDDEN_OWNERSHIP",
            status_code=status.HTTP_403_FORBIDDEN,
            details={"resource": resource, "resource_id": resource_id},
        )


class ResourceNotFoundError(DomainError):
    def __init__(self, resource: str, resource_id: Any):
        super().__init__(
            message=f"{resource} '{resource_id}' was not found.",
            code="RESOURCE_NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
            details={"resource": resource, "resource_id": resource_id},
        )


async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
                "request_id": request_id,
            }
        },
    )
