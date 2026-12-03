import hashlib
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class ShardState(str, Enum):
    ACTIVE = "ACTIVE"
    MIGRATING_READ_ONLY = "MIGRATING_READ_ONLY"
    DRAINING = "DRAINING"
    OFFLINE = "OFFLINE"


@dataclass
class ShardMetadata:
    shard_id: str
    state: ShardState = ShardState.ACTIVE
    capacity_weight: int = 100
    current_key_count: int = 0
    updated_at: float = field(default_factory=time.time)


class VersionedShardMap:
    """
    Production-style versioned shard router.
    Supports:
    1. Explicit customer_id -> shard_id overrides (pinned assignments and online migrations).
    2. Deterministic SHA-256 hash ring fallback (never Python's randomized built-in hash()).
    3. Shard-map versioning for coordinated rollout across FastAPI workers.
    4. Safe shard state management (ACTIVE, MIGRATING_READ_ONLY, DRAINING, OFFLINE).
    """

    def __init__(self, shard_ids: Optional[List[str]] = None):
        self._lock = threading.RLock()
        self._version: int = 1
        self._shards: Dict[str, ShardMetadata] = {}
        for sid in (shard_ids or ["shard_A", "shard_B"]):
            self._shards[sid] = ShardMetadata(shard_id=sid)

        # Pre-seeded explicit customer assignments matching architectural specification:
        # 1001 -> shard_A, 1002 -> shard_B, 1003 -> shard_A
        self._explicit_map: Dict[int, str] = {
            1001: "shard_A",
            1002: "shard_B",
            1003: "shard_A",
        }
        self._migration_locks: Dict[int, bool] = {}

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def list_shards(self) -> List[ShardMetadata]:
        with self._lock:
            return list(self._shards.values())

    def get_shard_metadata(self, shard_id: str) -> Optional[ShardMetadata]:
        with self._lock:
            return self._shards.get(shard_id)

    def set_shard_state(self, shard_id: str, state: ShardState) -> int:
        with self._lock:
            if shard_id not in self._shards:
                raise KeyError(f"Unknown shard_id: {shard_id}")
            self._shards[shard_id].state = state
            self._shards[shard_id].updated_at = time.time()
            self._version += 1
            return self._version

    @staticmethod
    def stable_hash(key: int) -> int:
        digest = hashlib.sha256(f"dce-shard-key:{int(key)}".encode("utf-8")).digest()
        return int.from_bytes(digest[:8], byteorder="big")

    def resolve_shard(self, shard_key: int) -> str:
        with self._lock:
            key_int = int(shard_key)
            if key_int in self._explicit_map:
                return self._explicit_map[key_int]
            ordered_shards = sorted(self._shards.keys())
            if not ordered_shards:
                raise RuntimeError("No shards configured in VersionedShardMap")
            idx = self.stable_hash(key_int) % len(ordered_shards)
            return ordered_shards[idx]

    def assign_key_explicitly(self, shard_key: int, target_shard_id: str) -> int:
        with self._lock:
            if target_shard_id not in self._shards:
                raise KeyError(f"Target shard '{target_shard_id}' is not registered")
            self._explicit_map[int(shard_key)] = target_shard_id
            self._version += 1
            return self._version

    def begin_key_migration(self, shard_key: int) -> None:
        with self._lock:
            self._migration_locks[int(shard_key)] = True
            self._version += 1

    def complete_key_migration(self, shard_key: int, target_shard_id: str) -> int:
        with self._lock:
            if target_shard_id not in self._shards:
                raise KeyError(f"Target shard '{target_shard_id}' is not registered")
            self._explicit_map[int(shard_key)] = target_shard_id
            self._migration_locks.pop(int(shard_key), None)
            self._version += 1
            return self._version

    def is_key_migrating(self, shard_key: int) -> bool:
        with self._lock:
            return self._migration_locks.get(int(shard_key), False)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "version": self._version,
                "shards": {
                    sid: {
                        "state": meta.state.value,
                        "capacity_weight": meta.capacity_weight,
                        "updated_at": meta.updated_at,
                    }
                    for sid, meta in self._shards.items()
                },
                "explicit_assignments": dict(self._explicit_map),
                "migrating_keys": list(self._migration_locks.keys()),
            }


shard_map = VersionedShardMap(["shard_A", "shard_B"])
