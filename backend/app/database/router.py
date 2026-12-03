from dataclasses import dataclass
from typing import List, Optional
from sqlalchemy.orm import Session
from app.core.errors import ShardUnavailableError, DomainError
from app.core.logging import shard_id_ctx
from app.database.connection import connection_manager
from app.database.replicas import replica_registry
from app.database.shard_map import shard_map, ShardState
from fastapi import status


@dataclass
class RoutedSession:
    session: Session
    shard_id: str
    node_role: str  # "primary" or replica_id
    fallback_to_primary: bool = False


class DatabaseRouter:
    """
    Centralized database routing coordinator.
    Enforces:
    - Authoritative writes always route to the shard primary.
    - Reads route to healthy, low-lag replicas unless:
      a) `force_primary=True` is requested (e.g., checkout/inventory/admin consistency),
      b) The entity has a recent write within the Read-After-Write window, or
      c) All replicas on the shard are unhealthy or lagging (automatic primary fallback).
    - Blocks writes when a shard or specific key is undergoing online migration.
    """

    def __init__(self) -> None:
        self._primary_health: dict[str, bool] = {"shard_A": True, "shard_B": True}

    def set_primary_health(self, shard_id: str, healthy: bool) -> None:
        self._primary_health[shard_id] = healthy
        if not healthy:
            shard_map.set_shard_state(shard_id, ShardState.OFFLINE)
        else:
            shard_map.set_shard_state(shard_id, ShardState.ACTIVE)

    def is_primary_healthy(self, shard_id: str) -> bool:
        return self._primary_health.get(shard_id, True)

    def resolve_shard_for_key(self, shard_key: Optional[int] = None) -> str:
        if shard_key is None:
            return "shard_A"
        return shard_map.resolve_shard(shard_key)

    def get_write_session(self, shard_key: Optional[int] = None, explicit_shard_id: Optional[str] = None) -> RoutedSession:
        shard_id = explicit_shard_id or self.resolve_shard_for_key(shard_key)
        shard_id_ctx.set(shard_id)

        meta = shard_map.get_shard_metadata(shard_id)
        if not self.is_primary_healthy(shard_id) or (meta and meta.state == ShardState.OFFLINE):
            raise ShardUnavailableError(shard_id=shard_id, reason="Primary node is offline or unreachable")

        if meta and meta.state in (ShardState.MIGRATING_READ_ONLY, ShardState.DRAINING):
            raise DomainError(
                message=f"Shard '{shard_id}' is currently in {meta.state.value} mode for rebalancing; writes are temporarily paused.",
                code="SHARD_WRITE_PAUSED",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if shard_key is not None and shard_map.is_key_migrating(shard_key):
            raise DomainError(
                message=f"Customer key {shard_key} is currently migrating between shards; please retry momentarily.",
                code="KEY_MIGRATION_IN_PROGRESS",
                status_code=status.HTTP_409_CONFLICT,
            )

        engine = connection_manager.get_primary_engine(shard_id)
        if shard_key is not None:
            replica_registry.record_write(shard_id, shard_key)
        return RoutedSession(
            session=connection_manager.get_session(engine),
            shard_id=shard_id,
            node_role="primary",
            fallback_to_primary=False,
        )

    def get_read_session(
        self,
        shard_key: Optional[int] = None,
        explicit_shard_id: Optional[str] = None,
        force_primary: bool = False,
    ) -> RoutedSession:
        shard_id = explicit_shard_id or self.resolve_shard_for_key(shard_key)
        shard_id_ctx.set(shard_id)

        # Check Read-After-Write consistency window
        if force_primary or replica_registry.requires_primary_for_read_after_write(shard_id, shard_key):
            if not self.is_primary_healthy(shard_id):
                raise ShardUnavailableError(shard_id=shard_id, reason="Primary required for consistent read but is offline")
            engine = connection_manager.get_primary_engine(shard_id)
            return RoutedSession(
                session=connection_manager.get_session(engine),
                shard_id=shard_id,
                node_role="primary",
                fallback_to_primary=False,
            )

        replica = replica_registry.select_read_replica(shard_id)
        if replica is not None:
            engine = connection_manager.get_replica_engine(shard_id, replica.replica_id)
            return RoutedSession(
                session=connection_manager.get_session(engine),
                shard_id=shard_id,
                node_role=replica.replica_id,
                fallback_to_primary=False,
            )

        # Fallback to primary when all replicas are unhealthy or lagging
        if not self.is_primary_healthy(shard_id):
            raise ShardUnavailableError(shard_id=shard_id, reason="All replicas and primary are unavailable")

        engine = connection_manager.get_primary_engine(shard_id)
        return RoutedSession(
            session=connection_manager.get_session(engine),
            shard_id=shard_id,
            node_role="primary",
            fallback_to_primary=True,
        )

    def get_all_shard_sessions(self, for_write: bool = False) -> List[RoutedSession]:
        sessions: List[RoutedSession] = []
        for shard_id in connection_manager.list_shard_ids():
            if for_write:
                sessions.append(self.get_write_session(explicit_shard_id=shard_id))
            else:
                sessions.append(self.get_read_session(explicit_shard_id=shard_id))
        return sessions


db_router = DatabaseRouter()
