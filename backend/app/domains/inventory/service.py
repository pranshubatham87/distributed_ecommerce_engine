import uuid
from typing import Any, Dict, List
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.errors import InsufficientStockError, OwnershipViolationError, ResourceNotFoundError
from app.database.transactions import atomic_write_transaction, read_only_session
from app.domains.catalog.models import ProductModel
from app.domains.catalog.repository import product_cache
from app.domains.inventory.models import InventoryModel, StockReservationModel
from app.domains.inventory.repository import InventoryRepository
from app.observability.metrics import metrics_registry


class InventoryService:
    """
    Centralizes stock checks, deadlock-free multi-item reservations, pessimistic locking,
    atomic stock decrements, and compensating stock releases.
    """

    @staticmethod
    def reserve_items_in_session(
        session: Session,
        order_uid: str,
        items: List[Dict[str, int]],
        use_pessimistic_lock: bool = True,
    ) -> List[StockReservationModel]:
        """
        Reserves multiple items inside an active transaction.
        CRITICAL DEADLOCK PREVENTION:
        Always sorts items by `product_id` ascending before acquiring row locks
        so concurrent orders with overlapping products (e.g. [P1, P2] vs [P2, P1])
        never deadlock each other.
        """
        sorted_items = sorted(items, key=lambda x: int(x["product_id"]))
        reservations: List[StockReservationModel] = []

        for item in sorted_items:
            pid = int(item["product_id"])
            qty = int(item["quantity"])

            if use_pessimistic_lock:
                inv_row = InventoryRepository.lock_inventory_row_for_update(session, pid)
                if inv_row is None:
                    raise ResourceNotFoundError("Inventory", pid)

            succeeded = InventoryRepository.atomic_decrement_stock(session, pid, qty)
            if not succeeded:
                metrics_registry.inc("inventory_conflicts_total")
                current = session.get(InventoryModel, pid)
                avail = current.stock if current else 0
                raise InsufficientStockError(product_id=pid, requested=qty, available=avail)

            res = StockReservationModel(
                reservation_uid=f"res_{uuid.uuid4().hex[:16]}",
                order_uid=order_uid,
                product_id=pid,
                quantity=qty,
                status="RESERVED",
            )
            session.add(res)
            reservations.append(res)
            product_cache.invalidate(f"product:{pid}")

        return reservations

    @staticmethod
    def release_reservations_in_session(session: Session, order_uid: str) -> int:
        reservations = list(
            session.scalars(
                select(StockReservationModel)
                .where(
                    StockReservationModel.order_uid == order_uid,
                    StockReservationModel.status == "RESERVED",
                )
                .order_by(StockReservationModel.product_id.asc())
            ).all()
        )
        released_count = 0
        for res in reservations:
            InventoryRepository.atomic_release_stock(session, res.product_id, res.quantity)
            res.status = "RELEASED"
            released_count += 1
            product_cache.invalidate(f"product:{res.product_id}")
        return released_count

    @staticmethod
    def list_vendor_inventory(vendor_id: int) -> List[Dict[str, Any]]:
        with read_only_session(explicit_shard_id="shard_A", force_primary=True) as routed:
            session = routed.session
            products = list(
                session.scalars(select(ProductModel).where(ProductModel.vendor_id == vendor_id)).all()
            )
            result = []
            for p in products:
                inv = session.get(InventoryModel, p.id)
                result.append(
                    {
                        "product_id": p.id,
                        "sku": p.sku,
                        "name": p.name,
                        "stock": inv.stock if inv else 0,
                        "reserved": inv.reserved if inv else 0,
                        "version": inv.version if inv else 1,
                    }
                )
            return result

    @staticmethod
    def adjust_stock(vendor_id: int, actor_role: str, product_id: int, stock_delta: int) -> Dict[str, Any]:
        payload: Dict[str, Any] = {}
        for shard_id in ("shard_A", "shard_B"):
            with atomic_write_transaction(explicit_shard_id=shard_id) as routed:
                session = routed.session
                prod = session.get(ProductModel, product_id)
                if not prod:
                    raise ResourceNotFoundError("Product", product_id)
                if actor_role != "admin" and prod.vendor_id != vendor_id:
                    raise OwnershipViolationError("Inventory", product_id)

                inv = InventoryRepository.lock_inventory_row_for_update(session, product_id)
                if not inv:
                    raise ResourceNotFoundError("Inventory", product_id)
                new_stock = inv.stock + stock_delta
                if new_stock < 0:
                    raise InsufficientStockError(product_id=product_id, requested=abs(stock_delta), available=inv.stock)
                inv.stock = new_stock
                inv.version += 1
                session.flush()
                if shard_id == "shard_A":
                    payload = {
                        "product_id": product_id,
                        "stock": inv.stock,
                        "reserved": inv.reserved,
                        "version": inv.version,
                    }
        product_cache.invalidate(f"product:{product_id}")
        return payload
