#!/usr/bin/env python3
"""
Executes controlled performance experiments (Section 7):
1. Query Efficiency: N+1 naive loading vs batched `selectinload` eager loading (query count & latency).
2. Cache Effectiveness: Database-only reads vs Redis Cache-Aside reads (hit ratio & latency).
3. Write Scaling & Shard Distribution: Order writes distributed across Shard A and Shard B.
4. Inventory Concurrency: 20 concurrent checkouts competing for 5 units (verifying zero overselling).
"""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("DCE_USE_SQLITE", "true")

from app.core.errors import InsufficientStockError
from app.database.connection import connection_manager
from app.database.transactions import read_only_session
from app.domains.catalog.repository import product_cache
from app.domains.catalog.schemas import ProductCreateRequest
from app.domains.catalog.service import CatalogService
from app.domains.orders.repository import OrderRepository
from app.domains.orders.schemas import CheckoutCreateRequest, CheckoutItemInput
from app.domains.orders.service import OrderService
from app.observability.metrics import metrics_registry


def run_benchmarks() -> dict:
    connection_manager.initialize()
    connection_manager.create_all_tables()
    product_cache.clear()

    prod = CatalogService.create_product(
        vendor_id=1,
        req=ProductCreateRequest(
            sku=f"PERF-BENCH-{int(time.time())}",
            name="Benchmark NVMe Array",
            price_cents=15000,
            initial_stock=1000,
        ),
    )

    # Seed 50 orders on customer 1001 (shard_A) and 50 orders on customer 1002 (shard_B)
    t_write_start = time.perf_counter()
    for i in range(50):
        OrderService.create_order_checkout(
            customer_id=1001,
            req=CheckoutCreateRequest(
                idempotency_key=f"bench-a-{i}-{int(time.time()*1000)}",
                items=[CheckoutItemInput(product_id=prod["id"], quantity=1)],
            ),
        )
        OrderService.create_order_checkout(
            customer_id=1002,
            req=CheckoutCreateRequest(
                idempotency_key=f"bench-b-{i}-{int(time.time()*1000)}",
                items=[CheckoutItemInput(product_id=prod["id"], quantity=1)],
            ),
        )
    write_100_ms = round((time.perf_counter() - t_write_start) * 1000.0, 2)

    # Experiment 1: N+1 vs Batched Eager Loading
    with read_only_session(explicit_shard_id="shard_A", force_primary=True) as routed:
        connection_manager.reset_query_counter()
        t0 = time.perf_counter()
        OrderRepository.list_orders_naive_n_plus_one(routed.session, customer_id=1001, limit=50)
        n_plus_one_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        n_plus_one_queries = connection_manager.query_counter

        routed.session.expire_all()
        connection_manager.reset_query_counter()
        t1 = time.perf_counter()
        eager_rows = OrderRepository.list_orders_eager(routed.session, customer_id=1001, limit=50)
        _ = [len(o.items) for o in eager_rows]
        eager_ms = round((time.perf_counter() - t1) * 1000.0, 2)
        eager_queries = connection_manager.query_counter

    # Experiment 2: Database-only vs Cache-Aside Reads
    product_cache.simulate_outage = True
    t_db_start = time.perf_counter()
    for _ in range(100):
        CatalogService.get_product(prod["id"])
    db_only_100_ms = round((time.perf_counter() - t_db_start) * 1000.0, 2)

    product_cache.simulate_outage = False
    product_cache.clear()
    t_cache_start = time.perf_counter()
    for _ in range(100):
        CatalogService.get_product(prod["id"])
    cached_100_ms = round((time.perf_counter() - t_cache_start) * 1000.0, 2)

    # Experiment 3: Concurrency Contention Test (20 threads competing for 5 units)
    hot_prod = CatalogService.create_product(
        vendor_id=1,
        req=ProductCreateRequest(
            sku=f"HOT-SKU-{int(time.time())}",
            name="Flash Sale GPU",
            price_cents=49900,
            initial_stock=5,
        ),
    )
    reserved_ok = 0
    rejected_conflict = 0

    def _compete(idx: int):
        return OrderService.create_order_checkout(
            customer_id=1001,
            req=CheckoutCreateRequest(
                idempotency_key=f"flash-{idx}-{int(time.time()*1000)}",
                items=[CheckoutItemInput(product_id=hot_prod["id"], quantity=1)],
            ),
        )

    with ThreadPoolExecutor(max_workers=20) as pool:
        for fut in [pool.submit(_compete, idx) for idx in range(20)]:
            try:
                fut.result()
                reserved_ok += 1
            except InsufficientStockError:
                rejected_conflict += 1

    report = {
        "n_plus_one_comparison": {
            "naive_queries_for_50_orders": n_plus_one_queries,
            "naive_latency_ms": n_plus_one_ms,
            "eager_selectinload_queries": eager_queries,
            "eager_latency_ms": eager_ms,
        },
        "cache_effectiveness_100_reads": {
            "database_only_ms": db_only_100_ms,
            "redis_cache_aside_ms": cached_100_ms,
            "cache_hit_ratio": metrics_registry.summary()["cache_hit_ratio"],
        },
        "sharded_writes_100_orders": {
            "total_duration_ms": write_100_ms,
            "shard_distribution": metrics_registry.summary()["shard_utilization"],
        },
        "inventory_concurrency_20_threads_for_5_units": {
            "successful_orders": reserved_ok,
            "rejected_insufficient_stock": rejected_conflict,
            "remaining_stock": CatalogService.get_product(hot_prod["id"])["stock"],
        },
    }
    print("[benchmark_queries] Results:")
    for section, vals in report.items():
        print(f"  {section}: {vals}")
    return report


if __name__ == "__main__":
    run_benchmarks()
