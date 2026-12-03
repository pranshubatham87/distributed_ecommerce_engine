# Failure Scenarios & Operational Runbooks

## 1. Replica Lag Spike or Replica Unreachable
- **Symptom**: `pg_wal_lsn_diff` exceeds `MAX_ACCEPTABLE_REPLICA_LAG_BYTES` (1 MB) or replica health check times out.
- **Automated Behavior**: `ReplicaRegistry.select_read_replica` marks the replica ineligible. If all replicas on a shard are ineligible, `DatabaseRouter.get_read_session` automatically falls back to the shard primary and increments `dce_primary_fallback_reads_total`.
- **Stale Read Prevention**: Customer order reads within `READ_AFTER_WRITE_WINDOW_SECONDS` (5s) after a write automatically route to the primary.

## 2. Shard Primary Failure & Split-Brain Prevention
- **Symptom**: Primary database container stops responding.
- **Automated Behavior**: `DatabaseRouter.get_write_session` raises `503 SHARD_UNAVAILABLE` immediately rather than hanging worker threads. Other shards (`shard_A` when `shard_B` fails) continue processing writes normally.
- **Controlled Promotion Runbook**:
  1. Fence the failed primary container (`STONITH` / network disconnect) so two writable primaries can never coexist (`writable_primaries_count == 1`).
  2. Promote the most caught-up standby replica (`pg_ctl promote`).
  3. Point shard primary configuration to the promoted standby and rejoin the former primary using `pg_rewind`.

## 3. Broker Outage & Duplicate Event Delivery
- **Symptom**: RabbitMQ is unreachable when an order commits, or delivers `OrderCreated` twice after a consumer ack timeout.
- **Automated Behavior**: `outbox_events` retains the committed event in `PENDING` state until `OutboxPublisher` succeeds. On duplicate delivery, `IdempotentEventConsumer` detects `(event_id, consumer_name)` in `processed_events` and returns `DUPLICATE_IGNORED`. Poison messages exceeding `max_attempts` move to the dead-letter queue (`broker.dlq`).
