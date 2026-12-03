import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.core.errors import (
    DomainError,
    IdempotencyConflictError,
    OwnershipViolationError,
    ResourceNotFoundError,
)
from app.database.router import db_router
from app.database.transactions import atomic_write_transaction, read_only_session
from app.domains.carts.repository import CartRepository
from app.domains.catalog.models import ProductModel
from app.domains.inventory.service import InventoryService
from app.domains.orders.models import (
    IdempotencyRecordModel,
    OrderEventPartitionedModel,
    OrderItemModel,
    OrderModel,
)
from app.domains.orders.repository import OrderRepository
from app.domains.orders.schemas import CheckoutCreateRequest, CheckoutQuoteRequest
from app.messaging.outbox import record_outbox_event
from app.observability.metrics import metrics_registry


class OrderService:
    """
    Owns order lifecycle, ACID checkout transactions, idempotency verification,
    read-after-write consistency routing, partitioned order event logging,
    and cross-shard order operations.
    """

    @staticmethod
    def _serialize_order(order: OrderModel, routed_node: str = "primary") -> Dict[str, Any]:
        return {
            "id": order.id,
            "global_order_uid": order.global_order_uid,
            "customer_id": order.customer_id,
            "shard_id": order.shard_id,
            "status": order.status,
            "total_cents": order.total_cents,
            "idempotency_key": order.idempotency_key,
            "shipping_address": order.shipping_address,
            "routed_node": routed_node,
            "created_at": order.created_at.isoformat() if order.created_at else None,
            "items": [
                {
                    "id": i.id,
                    "product_id": i.product_id,
                    "vendor_id": i.vendor_id,
                    "product_name": i.product_name,
                    "quantity": i.quantity,
                    "unit_price_cents": i.unit_price_cents,
                    "fulfilment_status": i.fulfilment_status,
                }
                for i in order.items
            ],
        }

    @staticmethod
    def quote_checkout(customer_id: int, req: CheckoutQuoteRequest) -> Dict[str, Any]:
        with read_only_session(shard_key=customer_id, force_primary=True) as routed:
            session = routed.session
            raw_items: List[Dict[str, int]] = []
            if req.items:
                raw_items = [{"product_id": i.product_id, "quantity": i.quantity} for i in req.items]
            else:
                cart = CartRepository.get_or_create_cart(session, customer_id)
                raw_items = [{"product_id": i.product_id, "quantity": i.quantity} for i in cart.items]

            if not raw_items:
                raise DomainError("Cannot quote an empty checkout.", code="EMPTY_CHECKOUT", status_code=400)

            lines = []
            total_cents = 0
            for entry in raw_items:
                prod = session.get(ProductModel, entry["product_id"])
                if not prod or prod.is_archived:
                    raise ResourceNotFoundError("Product", entry["product_id"])
                line_total = prod.price_cents * entry["quantity"]
                total_cents += line_total
                lines.append(
                    {
                        "product_id": prod.id,
                        "product_name": prod.name,
                        "unit_price_cents": prod.price_cents,
                        "quantity": entry["quantity"],
                        "line_total_cents": line_total,
                    }
                )
            return {
                "customer_id": customer_id,
                "shard_id": routed.shard_id,
                "items": lines,
                "total_cents": total_cents,
            }

    @staticmethod
    def create_order_checkout(customer_id: int, req: CheckoutCreateRequest) -> Dict[str, Any]:
        """
        Executes a complete ACID checkout workflow within a single shard transaction:
        1. Checks the idempotency key and returns stored response on safe retry.
        2. Resolves cart or explicit items and validates current catalog prices.
        3. Reserves inventory atomically with deadlock-safe lock ordering.
        4. Creates the order and order_items rows.
        5. Appends a partitioned OrderEvent record and a transactional Outbox event.
        6. Commits atomically (or rolls back completely if any step fails).
        """
        with atomic_write_transaction(shard_key=customer_id) as routed:
            session = routed.session
            shard_id = routed.shard_id

            if req.items is not None:
                requested_items = [
                    {"product_id": int(i.product_id), "quantity": int(i.quantity)} for i in req.items
                ]
            else:
                cart = CartRepository.get_or_create_cart(session, customer_id)
                requested_items = [
                    {"product_id": int(i.product_id), "quantity": int(i.quantity)} for i in cart.items
                ]

            request_fingerprint = OrderRepository.compute_request_hash(
                {
                    "customer_id": customer_id,
                    "shipping_address": req.shipping_address,
                    "items": sorted(requested_items, key=lambda x: x["product_id"]),
                }
            )

            # Step 1: Idempotency check
            existing_idem = OrderRepository.get_idempotency_record(session, req.idempotency_key)
            if existing_idem is not None:
                if existing_idem.request_hash != request_fingerprint:
                    raise IdempotencyConflictError(req.idempotency_key)
                metrics_registry.inc("idempotent_replays_total")
                stored = json.loads(existing_idem.response_json)
                stored["idempotent_replay"] = True
                return stored

            if not requested_items:
                raise DomainError("Checkout requires at least one item.", code="EMPTY_CHECKOUT", status_code=400)

            global_order_uid = f"ord_{shard_id}_{uuid.uuid4().hex[:14]}"

            # Step 2: Validate products & compute totals
            validated_products: Dict[int, ProductModel] = {}
            total_cents = 0
            for item in requested_items:
                prod = session.get(ProductModel, item["product_id"])
                if not prod or prod.is_archived:
                    raise ResourceNotFoundError("Product", item["product_id"])
                validated_products[prod.id] = prod
                total_cents += prod.price_cents * item["quantity"]

            # Step 3: Reserve inventory safely (pessimistic lock + conditional update)
            InventoryService.reserve_items_in_session(
                session=session,
                order_uid=global_order_uid,
                items=requested_items,
                use_pessimistic_lock=True,
            )

            # Step 4: Create Order and OrderItems
            order = OrderModel(
                global_order_uid=global_order_uid,
                customer_id=customer_id,
                shard_id=shard_id,
                status="PENDING_PAYMENT",
                total_cents=total_cents,
                idempotency_key=req.idempotency_key,
                shipping_address=req.shipping_address,
            )
            session.add(order)
            session.flush()

            for item in requested_items:
                prod = validated_products[item["product_id"]]
                session.add(
                    OrderItemModel(
                        order_id=order.id,
                        product_id=prod.id,
                        vendor_id=prod.vendor_id,
                        product_name=prod.name,
                        quantity=item["quantity"],
                        unit_price_cents=prod.price_cents,
                        fulfilment_status="PENDING",
                    )
                )

            # Clear cart if checkout was cart-based
            if req.items is None:
                cart = CartRepository.get_or_create_cart(session, customer_id)
                for ci in list(cart.items):
                    session.delete(ci)

            # Step 5: Partitioned historical event + Transactional Outbox event
            now_utc = datetime.now(timezone.utc)
            partition_month = now_utc.strftime("%Y-%m")
            event_payload = {
                "order_id": order.id,
                "global_order_uid": global_order_uid,
                "customer_id": customer_id,
                "shard_id": shard_id,
                "total_cents": total_cents,
                "status": order.status,
            }
            session.add(
                OrderEventPartitionedModel(
                    event_id=f"oevt_{uuid.uuid4().hex[:16]}",
                    order_uid=global_order_uid,
                    customer_id=customer_id,
                    partition_month=partition_month,
                    event_type="OrderCreated",
                    payload_json=json.dumps(event_payload),
                    occurred_at=now_utc,
                )
            )
            record_outbox_event(
                session=session,
                aggregate_type="Order",
                aggregate_id=global_order_uid,
                event_type="OrderCreated",
                payload=event_payload,
            )

            session.flush()
            session.refresh(order)
            serialized = OrderService._serialize_order(order, routed_node="primary")
            serialized["idempotent_replay"] = False

            # Save idempotency record inside the same ACID transaction
            session.add(
                IdempotencyRecordModel(
                    idempotency_key=req.idempotency_key,
                    customer_id=customer_id,
                    operation="CHECKOUT_CREATE_ORDER",
                    request_hash=request_fingerprint,
                    response_json=json.dumps(serialized),
                )
            )

            metrics_registry.inc("orders_created_total")
            metrics_registry.record_shard_write(shard_id)
            return serialized

    @staticmethod
    def get_customer_order(customer_id: int, order_id: int, actor_role: str = "customer") -> Dict[str, Any]:
        """
        Demonstrates Read-After-Write consistency:
        `read_only_session(shard_key=customer_id)` automatically checks `replica_registry`
        for recent writes by `customer_id`. If the customer just placed an order within
        the consistency window, the router serves the read from the shard primary;
        otherwise it routes to a healthy replica.
        """
        with read_only_session(shard_key=customer_id) as routed:
            if routed.node_role == "primary":
                metrics_registry.inc("primary_reads_total")
            else:
                metrics_registry.inc("replica_reads_total")

            order = routed.session.scalar(
                select(OrderModel)
                .options(selectinload(OrderModel.items))
                .where(OrderModel.id == order_id)
            )
            if not order:
                raise ResourceNotFoundError("Order", order_id)
            if actor_role != "admin" and order.customer_id != customer_id:
                raise OwnershipViolationError("Order", order_id)
            return OrderService._serialize_order(order, routed_node=routed.node_role)

    @staticmethod
    def list_customer_orders(
        customer_id: int,
        cursor_id: Optional[int] = None,
        limit: int = 25,
    ) -> Dict[str, Any]:
        with read_only_session(shard_key=customer_id) as routed:
            orders = OrderRepository.list_orders_eager(
                session=routed.session,
                customer_id=customer_id,
                cursor_id=cursor_id,
                limit=limit,
            )
            next_cursor = orders[-1].id if len(orders) == limit else None
            return {
                "customer_id": customer_id,
                "shard_id": routed.shard_id,
                "routed_node": routed.node_role,
                "items": [OrderService._serialize_order(o, routed.node_role) for o in orders],
                "next_cursor": next_cursor,
            }

    @staticmethod
    def cancel_order(customer_id: int, order_id: int, actor_role: str = "customer") -> Dict[str, Any]:
        with atomic_write_transaction(shard_key=customer_id) as routed:
            session = routed.session
            order = session.scalar(
                select(OrderModel)
                .options(selectinload(OrderModel.items))
                .where(OrderModel.id == order_id)
            )
            if not order:
                raise ResourceNotFoundError("Order", order_id)
            if actor_role != "admin" and order.customer_id != customer_id:
                raise OwnershipViolationError("Order", order_id)
            if order.status in ("CANCELLED", "DELIVERED"):
                raise DomainError(f"Order in state '{order.status}' cannot be cancelled.", code="INVALID_ORDER_STATE")

            order.status = "CANCELLED"
            order.updated_at = datetime.now(timezone.utc)
            InventoryService.release_reservations_in_session(session, order.global_order_uid)

            record_outbox_event(
                session=session,
                aggregate_type="Order",
                aggregate_id=order.global_order_uid,
                event_type="OrderCancelled",
                payload={"order_id": order.id, "global_order_uid": order.global_order_uid, "customer_id": order.customer_id},
            )
            metrics_registry.inc("orders_cancelled_total")
            return OrderService._serialize_order(order, routed_node="primary")

    @staticmethod
    def list_vendor_order_items(vendor_id: int) -> List[Dict[str, Any]]:
        """
        Scatter-gather read across shards to fetch all order items belonging to a vendor.
        """
        results: List[Dict[str, Any]] = []
        for routed in db_router.get_all_shard_sessions(for_write=False):
            try:
                stmt = (
                    select(OrderItemModel)
                    .options(selectinload(OrderItemModel.order))
                    .where(OrderItemModel.vendor_id == vendor_id)
                    .order_by(OrderItemModel.id.desc())
                )
                items = list(routed.session.scalars(stmt).all())
                for item in items:
                    results.append(
                        {
                            "shard_id": routed.shard_id,
                            "order_id": item.order_id,
                            "global_order_uid": item.order.global_order_uid if item.order else None,
                            "product_id": item.product_id,
                            "product_name": item.product_name,
                            "quantity": item.quantity,
                            "unit_price_cents": item.unit_price_cents,
                            "fulfilment_status": item.fulfilment_status,
                        }
                    )
            finally:
                routed.session.close()
        return results

    @staticmethod
    def update_vendor_fulfilment(vendor_id: int, actor_role: str, order_id: int, status_val: str) -> Dict[str, Any]:
        for shard_id in ("shard_A", "shard_B"):
            with atomic_write_transaction(explicit_shard_id=shard_id) as routed:
                order = routed.session.scalar(
                    select(OrderModel)
                    .options(selectinload(OrderModel.items))
                    .where(OrderModel.id == order_id)
                )
                if not order:
                    continue
                matched = [i for i in order.items if i.vendor_id == vendor_id or actor_role == "admin"]
                if not matched:
                    raise OwnershipViolationError("OrderFulfilment", order_id)
                for item in matched:
                    item.fulfilment_status = status_val
                if all(i.fulfilment_status == "DELIVERED" for i in order.items):
                    order.status = "COMPLETED"
                return OrderService._serialize_order(order, routed_node="primary")
        raise ResourceNotFoundError("Order", order_id)

    @staticmethod
    def search_all_shards_orders(limit_per_shard: int = 50) -> Dict[str, Any]:
        """
        Distributed scatter-gather query across all shards with result merging
        sorted by `created_at` descending.
        """
        merged: List[Dict[str, Any]] = []
        for routed in db_router.get_all_shard_sessions(for_write=False):
            try:
                orders = OrderRepository.list_orders_eager(routed.session, limit=limit_per_shard)
                for o in orders:
                    merged.append(OrderService._serialize_order(o, routed_node=routed.node_role))
            finally:
                routed.session.close()
        merged.sort(key=lambda x: x["created_at"] or "", reverse=True)
        return {"total": len(merged), "orders": merged[:limit_per_shard]}
