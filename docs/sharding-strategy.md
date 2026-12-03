# Application-Level Sharding & Rebalancing Strategy

## 1. Why `customer_id` as the Initial Order Shard Key
Routing `carts`, `orders`, `order_items`, and `payments` by `customer_id` ensures that 100% of single-customer queries (viewing cart, placing an order, reading order history, initiating payment) execute against a **single shard** without distributed two-phase commit (`2PC`) overhead.

## 2. Versioned Shard Map (`VersionedShardMap`)
Instead of relying on `hash(customer_id) % shard_count` (which breaks across process restarts due to Python's `PYTHONHASHSEED` randomization and reshuffles almost all keys when `shard_count` changes), `app/database/shard_map.py` implements:
- **Explicit Key Pinning**: Lookup table mapping specific `customer_id` values (`1001 -> shard_A`, `1002 -> shard_B`, `1003 -> shard_A`) so individual hot customers can be migrated without moving other tenants.
- **Deterministic SHA-256 Fallback**: Unpinned customers map via `SHA-256("dce-shard-key:" + customer_id)`.
- **Online Rebalancing (`scripts/rebalance_shards.py`)**:
  1. Set per-key migration lock (`begin_key_migration(customer_id)`), returning a retryable `409` for in-flight writes to that key.
  2. Copy historical orders and order items from source shard to target shard idempotently using `global_order_uid`.
  3. Verify row counts and update the explicit map (`complete_key_migration`), incrementing `shard_map.version`.
