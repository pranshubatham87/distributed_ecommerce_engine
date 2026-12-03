import time
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from app.core.logging import generate_request_id, request_id_ctx, shard_id_ctx
from app.observability.metrics import metrics_registry


class RequestTracingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or generate_request_id()
        request_id_ctx.set(req_id)
        shard_id_ctx.set("unassigned")
        request.state.request_id = req_id

        t0 = time.perf_counter()
        metrics_registry.inc("http_requests_total")
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        metrics_registry.observe_latency(elapsed_ms)
        if response.status_code >= 400:
            metrics_registry.inc("http_errors_total")

        response.headers["X-Request-ID"] = req_id
        response.headers["X-Routed-Shard"] = shard_id_ctx.get()
        response.headers["X-Response-Time-Ms"] = f"{elapsed_ms:.2f}"
        return response
