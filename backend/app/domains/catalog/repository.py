import threading
import time
from typing import Any, Dict, List, Optional
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from app.core.config import settings
from app.domains.catalog.models import CategoryModel, ProductModel, ProductReviewModel
from app.observability.metrics import metrics_registry


class ProductCache:
    """
    Cache-aside implementation with TTL expiration, explicit invalidation,
    outage resilience, and per-key mutex locks to prevent cache stampedes.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._store: Dict[str, tuple[Any, float]] = {}
        self._key_locks: Dict[str, threading.Lock] = {}
        self.simulate_outage: bool = False

    def get_key_lock(self, key: str) -> threading.Lock:
        with self._lock:
            if key not in self._key_locks:
                self._key_locks[key] = threading.Lock()
            return self._key_locks[key]

    def get(self, key: str) -> Optional[Any]:
        if self.simulate_outage:
            metrics_registry.inc("cache_misses_total")
            return None
        with self._lock:
            entry = self._store.get(key)
            if not entry:
                metrics_registry.inc("cache_misses_total")
                return None
            value, expires_at = entry
            if time.time() > expires_at:
                self._store.pop(key, None)
                metrics_registry.inc("cache_misses_total")
                return None
            metrics_registry.inc("cache_hits_total")
            return value

    def set(self, key: str, value: Any, ttl_seconds: int = settings.product_cache_ttl_seconds) -> None:
        if self.simulate_outage:
            return
        with self._lock:
            self._store[key] = (value, time.time() + ttl_seconds)

    def invalidate(self, key: str) -> None:
        if self.simulate_outage:
            return
        with self._lock:
            self._store.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


product_cache = ProductCache()


class CatalogRepository:
    @staticmethod
    def get_product_by_id(session: Session, product_id: int) -> Optional[ProductModel]:
        return session.scalar(select(ProductModel).where(ProductModel.id == product_id))

    @staticmethod
    def optimistic_update_product(
        session: Session,
        product_id: int,
        expected_version: int,
        values: Dict[str, Any],
    ) -> int:
        """
        Executes an atomic optimistic-locking conditional UPDATE:
        UPDATE products SET ..., version = version + 1
        WHERE id = :product_id AND version = :expected_version
        Returns the number of affected rows (0 if version conflict occurred).
        """
        stmt = (
            update(ProductModel)
            .where(ProductModel.id == product_id, ProductModel.version == expected_version)
            .values(**values, version=ProductModel.version + 1)
        )
        result = session.execute(stmt)
        return result.rowcount or 0
