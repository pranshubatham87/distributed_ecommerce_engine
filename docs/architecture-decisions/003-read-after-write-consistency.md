# ADR 003: Sticky Primary Window for Read-After-Write Consistency

- **Status**: Accepted
- **Context**: Asynchronous PostgreSQL streaming replication introduces non-zero replication lag. A customer who creates an order and immediately redirects to `/orders/{id}` could see a `404 Not Found` if routed to a lagging read replica.
- **Decision**: Record `(shard_id, customer_id) -> write_timestamp` in `ReplicaRegistry` on every write and route reads for that customer to the shard primary for `READ_AFTER_WRITE_WINDOW_SECONDS` (5 seconds), while also disqualifying any replica whose lag exceeds `1 MB` or `2.0s`.
- **Consequences**: Eliminates read-after-write anomalies while offloading steady-state catalog and historical reads to replicas.
