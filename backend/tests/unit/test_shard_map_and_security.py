from app.core.security import create_jwt_token, decode_jwt_token, hash_password, verify_password
from app.database.shard_map import VersionedShardMap, ShardState


def test_password_hashing_and_jwt_roundtrip():
    hashed = hash_password("correct-horse-battery-staple")
    assert verify_password("correct-horse-battery-staple", hashed) is True
    assert verify_password("wrong-password", hashed) is False

    token = create_jwt_token(subject=1001, role="customer", token_type="access")
    decoded = decode_jwt_token(token)
    assert decoded["sub"] == "1001"
    assert decoded["role"] == "customer"


def test_versioned_shard_map_deterministic_routing_and_version_bumps():
    smap = VersionedShardMap(["shard_A", "shard_B"])
    initial_version = smap.version

    # Explicit pre-seeded keys from specification: 1001 -> shard_A, 1002 -> shard_B, 1003 -> shard_A
    assert smap.resolve_shard(1001) == "shard_A"
    assert smap.resolve_shard(1002) == "shard_B"
    assert smap.resolve_shard(1003) == "shard_A"

    # Unpinned key uses deterministic SHA-256 hash
    unpinned_shard = smap.resolve_shard(99999)
    assert unpinned_shard in ("shard_A", "shard_B")
    assert smap.resolve_shard(99999) == unpinned_shard

    # Online migration & explicit reassignment increments version
    smap.begin_key_migration(1001)
    assert smap.is_key_migrating(1001) is True
    new_ver = smap.complete_key_migration(1001, "shard_B")
    assert new_ver > initial_version
    assert smap.is_key_migrating(1001) is False
    assert smap.resolve_shard(1001) == "shard_B"
