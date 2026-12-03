#!/usr/bin/env python3
"""
Executes a database backup and restoration integrity verification drill across
Shard A and Shard B, verifying cryptographic SHA-256 checksums of all orders and payments.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("DCE_USE_SQLITE", "true")

from app.database.connection import connection_manager
from app.domains.identity.platform_ops import backup_recovery_service


def main() -> None:
    connection_manager.ensure_initialized()
    connection_manager.create_all_tables()
    for shard_id in ("shard_A", "shard_B"):
        report = backup_recovery_service.create_and_verify_shard_backup(shard_id)
        print(f"[backup_and_restore_drill] {shard_id}: {report}")


if __name__ == "__main__":
    main()
