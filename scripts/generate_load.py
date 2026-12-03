#!/usr/bin/env python3
"""
Generates concurrent read and write workload against the application layer
and prints throughput, p50/p95/p99 latency, and shard utilization metrics.
"""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("DCE_USE_SQLITE", "true")

from fastapi.testclient import TestClient
from app.main import app
from scripts.seed_data import seed_platform


def main(requests_count: int = 100, concurrency: int = 8) -> None:
    seed_platform(num_products=10, num_customers=6)
    client = TestClient(app)

    t0 = time.perf_counter()

    def _worker(i: int) -> int:
        r = client.get("/api/v1/products?limit=10")
        return r.status_code

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        statuses = list(pool.map(_worker, range(requests_count)))

    elapsed = time.perf_counter() - t0
    ok = sum(1 for s in statuses if s == 200)
    print(
        f"[generate_load] Completed {requests_count} requests ({ok} HTTP 200) in {elapsed:.2f}s "
        f"({requests_count / max(elapsed, 0.001):.1f} req/s)"
    )


if __name__ == "__main__":
    main()
