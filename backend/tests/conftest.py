import os
import tempfile
import pytest
from fastapi.testclient import TestClient

os.environ["DCE_USE_SQLITE"] = "true"

from app.core.config import ShardNodeConfig
from app.database.connection import connection_manager
from app.database.replicas import replica_registry
from app.database.router import db_router
from app.database.shard_map import shard_map, ShardState
from app.domains.catalog.repository import product_cache
from app.main import app
from app.messaging.publisher import broker


@pytest.fixture()
def isolated_cluster(tmp_path):
    """
    Creates an isolated multi-shard database environment with independent SQLite files
    for Shard A and Shard B primaries and replicas so every test starts cleanly.
    """
    shard_a_db = f"sqlite:///{tmp_path / 'shard_a.db'}"
    shard_b_db = f"sqlite:///{tmp_path / 'shard_b.db'}"

    configs = {
        "shard_A": ShardNodeConfig(
            shard_id="shard_A",
            primary_url=shard_a_db,
            replica_urls=[shard_a_db, shard_a_db],
        ),
        "shard_B": ShardNodeConfig(
            shard_id="shard_B",
            primary_url=shard_b_db,
            replica_urls=[shard_b_db, shard_b_db],
        ),
    }
    connection_manager.initialize(custom_configs=configs)
    connection_manager.create_all_tables()
    connection_manager.reset_query_counter()
    product_cache.clear()
    product_cache.simulate_outage = False
    broker.queues.clear()
    broker.dlq.clear()
    broker.fail_publish = False
    db_router.set_primary_health("shard_A", True)
    db_router.set_primary_health("shard_B", True)
    shard_map.set_shard_state("shard_A", ShardState.ACTIVE)
    shard_map.set_shard_state("shard_B", ShardState.ACTIVE)
    for sid in ("shard_A", "shard_B"):
        for rep in replica_registry.get_shard_replicas(sid):
            replica_registry.update_replica_telemetry(sid, rep.replica_id, healthy=True, lag_bytes=0, lag_seconds=0.0)
    yield connection_manager


@pytest.fixture()
def client(isolated_cluster):
    with TestClient(app) as c:
        yield c
