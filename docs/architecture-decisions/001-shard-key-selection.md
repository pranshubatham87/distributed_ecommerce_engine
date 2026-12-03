# ADR 001: Customer-Centric Shard Key with Versioned Map

- **Status**: Accepted
- **Context**: We must distribute write-heavy order workloads across independent PostgreSQL shard groups while preserving single-shard ACID transactions for customer checkout and order history queries.
- **Decision**: Partition `carts`, `orders`, `order_items`, and `payments` by `customer_id` using a `VersionedShardMap` backed by explicit overrides + deterministic SHA-256 hashing, and assign globally unique order identifiers (`ord_<shard>_<uuid>`).
- **Consequences**: Customer order history and checkout remain shard-local; vendor and admin cross-shard views use scatter-gather queries or asynchronous projections.
