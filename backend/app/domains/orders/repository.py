import hashlib
import json
from typing import Any, Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from app.domains.orders.models import IdempotencyRecordModel, OrderItemModel, OrderModel


class OrderRepository:
    @staticmethod
    def compute_request_hash(payload: Dict[str, Any]) -> str:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def get_idempotency_record(session: Session, idempotency_key: str) -> Optional[IdempotencyRecordModel]:
        return session.scalar(
            select(IdempotencyRecordModel).where(IdempotencyRecordModel.idempotency_key == idempotency_key)
        )

    @staticmethod
    def list_orders_eager(
        session: Session,
        customer_id: Optional[int] = None,
        cursor_id: Optional[int] = None,
        limit: int = 50,
    ) -> List[OrderModel]:
        """
        N+1 Query Elimination:
        Uses `selectinload(OrderModel.items)` so loading 100 orders executes at most 2 SQL statements
        (1 for orders + 1 batched IN query for order_items) instead of 101 queries.
        """
        stmt = select(OrderModel).options(selectinload(OrderModel.items))
        if customer_id is not None:
            stmt = stmt.where(OrderModel.customer_id == customer_id)
        if cursor_id is not None:
            stmt = stmt.where(OrderModel.id < cursor_id)
        stmt = stmt.order_by(OrderModel.id.desc()).limit(limit)
        return list(session.scalars(stmt).all())

    @staticmethod
    def list_orders_naive_n_plus_one(
        session: Session,
        customer_id: Optional[int] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """
        Baseline comparison helper used ONLY by benchmark/acceptance tests to demonstrate
        the N+1 query problem vs `list_orders_eager`.
        """
        stmt = select(OrderModel)
        if customer_id is not None:
            stmt = stmt.where(OrderModel.customer_id == customer_id)
        stmt = stmt.order_by(OrderModel.id.desc()).limit(limit)
        orders = list(session.scalars(stmt).all())
        out = []
        for o in orders:
            items = list(
                session.scalars(select(OrderItemModel).where(OrderItemModel.order_id == o.id)).all()
            )
            out.append({"order_id": o.id, "item_count": len(items)})
        return out
