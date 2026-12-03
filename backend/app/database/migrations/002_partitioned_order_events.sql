-- 002_partitioned_order_events.sql
-- Declarative monthly range partitioning on order_events by occurred_at timestamp

CREATE TABLE IF NOT EXISTS order_events_partitioned (
    event_id VARCHAR(64) NOT NULL,
    order_id BIGINT NOT NULL,
    customer_id BIGINT NOT NULL,
    event_type VARCHAR(64) NOT NULL,
    payload_json TEXT NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (event_id, occurred_at)
) PARTITION BY RANGE (occurred_at);

CREATE TABLE IF NOT EXISTS order_events_y2026m09 PARTITION OF order_events_partitioned
    FOR VALUES FROM ('2026-09-01 00:00:00+00') TO ('2026-10-01 00:00:00+00');

CREATE TABLE IF NOT EXISTS order_events_y2026m10 PARTITION OF order_events_partitioned
    FOR VALUES FROM ('2026-10-01 00:00:00+00') TO ('2026-11-01 00:00:00+00');

CREATE TABLE IF NOT EXISTS order_events_y2026m11 PARTITION OF order_events_partitioned
    FOR VALUES FROM ('2026-11-01 00:00:00+00') TO ('2026-12-01 00:00:00+00');

CREATE TABLE IF NOT EXISTS order_events_y2026m12 PARTITION OF order_events_partitioned
    FOR VALUES FROM ('2026-12-01 00:00:00+00') TO ('2027-01-01 00:00:00+00');

CREATE TABLE IF NOT EXISTS order_events_default PARTITION OF order_events_partitioned DEFAULT;

CREATE INDEX IF NOT EXISTS idx_order_events_part_order_id
    ON order_events_partitioned (order_id, occurred_at DESC);
