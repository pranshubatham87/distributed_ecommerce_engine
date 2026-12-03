import threading
import time
from typing import Dict, List


class MetricsRegistry:
    """
    Collects Prometheus-compatible metrics for HTTP requests, database query latencies,
    shard utilization, cache hit/miss ratios, and replication lag.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.counters: Dict[str, int] = {
            "http_requests_total": 0,
            "http_errors_total": 0,
            "orders_created_total": 0,
            "orders_cancelled_total": 0,
            "inventory_conflicts_total": 0,
            "optimistic_lock_conflicts_total": 0,
            "idempotent_replays_total": 0,
            "cache_hits_total": 0,
            "cache_misses_total": 0,
            "replica_reads_total": 0,
            "primary_reads_total": 0,
            "primary_fallback_reads_total": 0,
        }
        self.shard_Order_counts: Dict[str, int] = {"shard_A": 0, "shard_B": 0}
        self.latencies_ms: List[float] = []

    def inc(self, metric_name: str, amount: int = 1) -> None:
        with self._lock:
            self.counters[metric_name] = self.counters.get(metric_name, 0) + amount

    def record_shard_write(self, shard_id: str) -> None:
        with self._lock:
            self.shard_Order_counts[shard_id] = self.shard_Order_counts.get(shard_id, 0) + 1

    def observe_latency(self, duration_ms: float) -> None:
        with self._lock:
            self.latencies_ms.append(duration_ms)
            if len(self.latencies_ms) > 5000:
                self.latencies_ms = self.latencies_ms[-5000:]

    def summary(self) -> dict:
        with self._lock:
            sorted_lat = sorted(self.latencies_ms)
            n = len(sorted_lat)
            p50 = sorted_lat[int(n * 0.50)] if n else 0.0
            p95 = sorted_lat[int(n * 0.95)] if n else 0.0
            p99 = sorted_lat[int(n * 0.99)] if n else 0.0
            hits = self.counters.get("cache_hits_total", 0)
            misses = self.counters.get("cache_misses_total", 0)
            hit_ratio = round(hits / (hits + misses), 4) if (hits + misses) > 0 else 0.0
            return {
                "counters": dict(self.counters),
                "shard_utilization": dict(self.shard_Order_counts),
                "cache_hit_ratio": hit_ratio,
                "latency_ms": {
                    "count": n,
                    "p50": round(p50, 2),
                    "p95": round(p95, 2),
                    "p99": round(p99, 2),
                },
            }

    def export_prometheus_text(self) -> str:
        snap = self.summary()
        lines = []
        for k, v in snap["counters"].items():
            lines.append(f"# TYPE dce_{k} counter")
            lines.append(f"dce_{k} {v}")
        for shard_id, count in snap["shard_utilization"].items():
            lines.append(f'dce_shard_writes_total{{shard="{shard_id}"}} {count}')
        lines.append(f"dce_cache_hit_ratio {snap['cache_hit_ratio']}")
        lines.append(f"dce_http_latency_p95_ms {snap['latency_ms']['p95']}")
        return "\n".join(lines) + "\n"


metrics_registry = MetricsRegistry()
