# Distributed Commerce Engine — A Database Scaling & Reliability Platform

A production-style multi-vendor e-commerce order processing platform engineered around **PostgreSQL streaming replication**, **application-level horizontal sharding**, **ACID transaction guarantees**, **optimistic and pessimistic concurrency control**, **transactional outbox messaging**, and **high availability**.

---

## Core Engineering Capabilities

1. **Database Scaling**
   - **Application-Level Sharding (`database/shard_map.py`, `database/router.py`)**: Versioned shard map (`v1`, `v2`, ...) with deterministic SHA-256 hash fallback, explicit customer-to-shard pinning, and online shard migration state tracking (`ACTIVE`, `MIGRATING_READ_ONLY`, `DRAINING`).
   - **Read-Replica Routing (`database/replicas.py`)**: Health-aware and replication-lag-aware replica selection with automatic fallback to shard primary when replicas breach lag thresholds or become unreachable.
   - **Read-After-Write Consistency**: Sticky primary routing window (`READ_AFTER_WRITE_WINDOW_SECONDS`) and LSN tracking so customers immediately see newly created orders without stale-read anomalies.
   - **Time-Range Table Partitioning (`database/migrations/002_partitioned_order_events.sql`)**: Monthly range partitions on `order_events` and `audit_logs` with automated future partition creation and partition pruning.

2. **Consistency & Concurrency Control**
   - **Optimistic Locking**: Version-checked updates (`version = version + 1 WHERE id = :id AND version = :expected_version`) on product catalog edits returning `409 Conflict` on lost-update attempts.
   - **Pessimistic Locking & Atomic Stock Decrements**: `SELECT ... FOR UPDATE` and deterministic lock ordering (sorted by `product_id`) alongside conditional atomic updates (`UPDATE inventory SET stock = stock - :qty WHERE product_id = :pid AND stock >= :qty`) to guarantee zero overselling under high concurrency.
   - **Idempotency Keys**: Stored request hashes and deterministic responses for `/checkout` and `/orders/{order_id}/payments` so client retries never double-charge or double-reserve.
   - **Cross-Shard Saga Orchestration**: Two-phase inventory reservation with compensating release actions when an order spans products across multiple shards.

3. **Reliability & Asynchronous Workflows**
   - **Transactional Outbox (`messaging/outbox.py`)**: Events (`OrderCreated`, `PaymentInitiated`, `StockReserved`, `OrderCancelled`) are persisted in the same local database transaction as business state changes before asynchronous publication to RabbitMQ.
   - **Idempotent Consumers & Dead-Letter Queues (`messaging/consumers.py`)**: Deduplicated event processing via `processed_events` table, exponential backoff retries, and poison-message isolation.
   - **Reconciliation Worker (`workers/reconciliation_worker.py`)**: Detects stuck pending orders and payment provider state mismatches and repairs or flags them automatically.

4. **Performance & Observability**
   - **N+1 Query Elimination**: Batched relationship preloading (`selectinload` / `joinedload`) and query-counter assertions in automated tests.
   - **Cursor-Based Pagination**: Keyset pagination `(created_at, id)` for unbounded order history and product listings.
   - **Cache-Aside with Stampede Protection**: Redis caching for product catalog reads with mutex lock acquisition on cache misses and explicit invalidation on vendor product updates.
   - **Prometheus & Grafana Observability**: Query latency histograms, replica lag gauges, shard utilization counters, connection pool saturation, and structured request-ID tracing.

---

## Quick Start

### 1. Start the Full Infrastructure Stack (Docker Compose)
```bash
cd infrastructure
docker compose up --build -d
```

### 2. Run Automated Verification & Concurrency Tests Locally
```bash
cd backend
pytest -v
```

### 3. Run Reproducible Benchmarks & Failure Drills
```bash
python3 scripts/seed_data.py --customers 1000 --products 500
python3 scripts/benchmark_queries.py
python3 scripts/verify_replication.py
python3 scripts/rebalance_shards.py --customer-id 1001 --target-shard shard_B --dry-run
```

---

## Documentation Index

- [`docs/architecture.md`](docs/architecture.md) — Service boundaries, modular monolith layout, and database topology
- [`docs/api-specification.md`](docs/api-specification.md) — Complete `/api/v1` REST contract across Guest, Customer, Vendor, Admin, and Internal roles
- [`docs/database-design.md`](docs/database-design.md) — Relational schema, indexes, constraints, and monthly partitioning strategy
- [`docs/sharding-strategy.md`](docs/sharding-strategy.md) — Versioned shard map, cross-shard queries, global IDs, and zero-downtime rebalancing
- [`docs/failure-scenarios.md`](docs/failure-scenarios.md) — Runbooks for replica lag, primary failover, split-brain prevention, and worker recovery
- [`docs/architecture-decisions/`](docs/architecture-decisions/) — ADRs for shard keys, isolation levels, read-after-write consistency, and outbox/saga patterns
