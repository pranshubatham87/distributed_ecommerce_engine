import threading
from typing import Dict
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session
from app.core.config import settings, ShardNodeConfig
from app.database.replicas import replica_registry


class Base(DeclarativeBase):
    pass


class ConnectionManager:
    """
    Manages SQLAlchemy Engine pools for each shard primary and its read replicas.
    Tracks query execution counts per engine to enable deterministic N+1 query tests.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._primary_engines: Dict[str, Engine] = {}
        self._replica_engines: Dict[str, Dict[str, Engine]] = {}
        self._session_factories: Dict[Engine, sessionmaker] = {}
        self.query_counter: int = 0
        self.query_log: list[str] = []
        self._initialized = False

    def _build_engine(self, url: str) -> Engine:
        if url.startswith("sqlite"):
            engine = create_engine(
                url,
                connect_args={"check_same_thread": False},
                future=True,
            )
        else:
            engine = create_engine(
                url,
                pool_size=settings.db_pool_size,
                max_overflow=settings.db_max_overflow,
                pool_timeout=settings.db_pool_timeout_seconds,
                pool_pre_ping=True,
                future=True,
            )

        @event.listens_for(engine, "before_cursor_execute")
        def _count_queries(conn, cursor, statement, parameters, context, executemany):
            self.query_counter += 1
            if len(self.query_log) < 500:
                self.query_log.append(statement)

        return engine

    def initialize(self, custom_configs: Dict[str, ShardNodeConfig] | None = None) -> None:
        with self._lock:
            configs = custom_configs or settings.get_shard_configs()
            self._primary_engines.clear()
            self._replica_engines.clear()
            self._session_factories.clear()

            for shard_id, cfg in configs.items():
                p_engine = self._build_engine(cfg.primary_url)
                self._primary_engines[shard_id] = p_engine
                self._session_factories[p_engine] = sessionmaker(
                    bind=p_engine, autocommit=False, autoflush=False, expire_on_commit=False
                )
                self._replica_engines[shard_id] = {}
                for idx, rep_url in enumerate(cfg.replica_urls, start=1):
                    rep_id = f"{shard_id}_replica_{idx}"
                    r_engine = self._build_engine(rep_url)
                    self._replica_engines[shard_id][rep_id] = r_engine
                    self._session_factories[r_engine] = sessionmaker(
                        bind=r_engine, autocommit=False, autoflush=False, expire_on_commit=False
                    )
                    replica_registry.register_replica(shard_id, rep_id, rep_url)

            self._initialized = True

    def ensure_initialized(self) -> None:
        if not self._initialized:
            self.initialize()

    def create_all_tables(self) -> None:
        self.ensure_initialized()
        seen_urls = set()
        for shard_id, engine in self._primary_engines.items():
            if str(engine.url) not in seen_urls:
                Base.metadata.create_all(bind=engine)
                seen_urls.add(str(engine.url))
            for rep_engine in self._replica_engines.get(shard_id, {}).values():
                if str(rep_engine.url) not in seen_urls:
                    Base.metadata.create_all(bind=rep_engine)
                    seen_urls.add(str(rep_engine.url))

    def get_primary_engine(self, shard_id: str) -> Engine:
        self.ensure_initialized()
        if shard_id not in self._primary_engines:
            raise KeyError(f"Primary engine for shard '{shard_id}' not found")
        return self._primary_engines[shard_id]

    def get_replica_engine(self, shard_id: str, replica_id: str) -> Engine:
        self.ensure_initialized()
        return self._replica_engines[shard_id][replica_id]

    def get_session(self, engine: Engine) -> Session:
        self.ensure_initialized()
        factory = self._session_factories.get(engine)
        if factory is None:
            factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
            self._session_factories[engine] = factory
        return factory()

    def reset_query_counter(self) -> None:
        self.query_counter = 0
        self.query_log.clear()

    def list_shard_ids(self) -> list[str]:
        self.ensure_initialized()
        return sorted(self._primary_engines.keys())


connection_manager = ConnectionManager()
