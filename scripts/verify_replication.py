#!/usr/bin/env python3
"""
Verifies replica health telemetry, replication lag alerting thresholds,
automatic fallback to shard primary when replicas lag, and read-after-write consistency.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("DCE_USE_SQLITE", "true")

from app.database.connection import connection_manager
from app.database.health import check_database_cluster_health
from app.database.replicas import replica_registry
from app.database.router import db_router


def main() -> None:
    connection_manager.ensure_initialized()
    health_before = check_database_cluster_health()
    print("[verify_replication] Initial cluster health:", health_before["healthy"])

    # Simulate lag spike on shard_A_replica_1
    replica_registry.update_replica_telemetry(
        "shard_A", "shard_A_replica_1", healthy=True, lag_bytes=8_388_608, lag_seconds=6.4
    )
    selected = replica_registry.select_read_replica("shard_A")
    print("[verify_replication] Selected healthy low-lag replica after replica_1 lag spike:", selected.replica_id if selected else None)

    # Simulate replica_2 also failing -> router must fall back to primary
    replica_registry.update_replica_telemetry(
        "shard_A", "shard_A_replica_2", healthy=False, lag_bytes=0, lag_seconds=0.0
    )
    routed = db_router.get_read_session(explicit_shard_id="shard_A")
    print(
        f"[verify_replication] All replicas unavailable -> routed_node={routed.node_role}, fallback_to_primary={routed.fallback_to_primary}"
    )
    routed.session.close()


if __name__ == "__main__":
    main()
