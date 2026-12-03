# ADR 004: Transactional Outbox & Asynchronous Payment Reconciliation

- **Status**: Accepted
- **Context**: Dual-writing to PostgreSQL and RabbitMQ risks lost events on process crash, and calling an external payment gateway inside a database transaction holds row locks across network timeouts.
- **Decision**: Persist `outbox_events` inside the local ACID checkout transaction, execute external payment calls outside the database transaction using idempotency keys, and run `ReconciliationWorker` to repair divergences between provider status and internal order status.
- **Consequences**: At-least-once event delivery paired with idempotent consumers (`processed_events`) guarantees eventual consistency without long-held database locks.
