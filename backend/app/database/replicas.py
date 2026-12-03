import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from app.core.config import settings


@dataclass
class ReplicaStatus:
    replica_id: str
    shard_id: str
    url: str
    healthy: bool = True
    lag_bytes: int = 0
    lag_seconds: float = 0.0
    last_checked_at: float = field(default_factory=time.time)
    consecutive_failures: int = 0

    def is_eligible_for_reads(
        self,
        max_lag_bytes: int = settings.max_acceptable_replica_lag_bytes,
        max_lag_seconds: float = settings.max_acceptable_replica_lag_seconds,
    ) -> bool:
        if not self.healthy:
            return False
        if self.lag_bytes > max_lag_bytes:
            return False
        if self.lag_seconds > max_lag_seconds:
            return False
        return True


class ReplicaRegistry:
    """
    Maintains read-replica health and replication lag telemetry per shard.
    Provides round-robin selection over healthy, low-lag replicas and
    tracks recent writes per (shard_id, customer_id) to guarantee
    read-after-write consistency.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._replicas: Dict[str, List[ReplicaStatus]] = {}
        self._rr_counters: Dict[str, int] = {}
        self._recent_writes: Dict[tuple, float] = {}

    def register_replica(self, shard_id: str, replica_id: str, url: str) -> None:
        with self._lock:
            bucket = self._replicas.setdefault(shard_id, [])
            for existing in bucket:
                if existing.replica_id == replica_id:
                    existing.url = url
                    return
            bucket.append(ReplicaStatus(replica_id=replica_id, shard_id=shard_id, url=url))
            self._rr_counters.setdefault(shard_id, 0)

    def update_replica_telemetry(
        self,
        shard_id: str,
        replica_id: str,
        healthy: bool,
        lag_bytes: int = 0,
        lag_seconds: float = 0.0,
    ) -> None:
        with self._lock:
            for rep in self._replicas.get(shard_id, []):
                if rep.replica_id == replica_id:
                    rep.healthy = healthy
                    rep.lag_bytes = lag_bytes
                    rep.lag_seconds = lag_seconds
                    rep.last_checked_at = time.time()
                    rep.consecutive_failures = 0 if healthy else rep.consecutive_failures + 1
                    return

    def record_write(self, shard_id: str, entity_key: Optional[int] = None) -> None:
        with self._lock:
            now = time.time()
            self._recent_writes[(shard_id, entity_key)] = now

    def requires_primary_for_read_after_write(
        self,
        shard_id: str,
        entity_key: Optional[int] = None,
        window_seconds: Optional[float] = None,
    ) -> bool:
        if entity_key is None:
            return False
        win = window_seconds if window_seconds is not None else settings.read_after_write_window_seconds
        with self._lock:
            last_write = self._recent_writes.get((shard_id, entity_key))
            if last_write is None:
                return False
            if (time.time() - last_write) <= win:
                return True
            self._recent_writes.pop((shard_id, entity_key), None)
            return False

    def select_read_replica(self, shard_id: str) -> Optional[ReplicaStatus]:
        with self._lock:
            candidates = [
                r for r in self._replicas.get(shard_id, []) if r.is_eligible_for_reads()
            ]
            if not candidates:
                return None
            idx = self._rr_counters.get(shard_id, 0) % len(candidates)
            self._rr_counters[shard_id] = idx + 1
            return candidates[idx]

    def get_shard_replicas(self, shard_id: str) -> List[ReplicaStatus]:
        with self._lock:
            return list(self._replicas.get(shard_id, []))

    def snapshot(self) -> Dict[str, List[dict]]:
        with self._lock:
            return {
                shard_id: [
                    {
                        "replica_id": r.replica_id,
                        "healthy": r.healthy,
                        "lag_bytes": r.lag_bytes,
                        "lag_seconds": r.lag_seconds,
                        "eligible": r.is_eligible_for_reads(),
                        "consecutive_failures": r.consecutive_failures,
                        "last_checked_at": r.last_checked_at,
                    }
                    for r in replicas
                ]
                for shard_id, replicas in self._replicas.items()
            }


replica_registry = ReplicaRegistry()
