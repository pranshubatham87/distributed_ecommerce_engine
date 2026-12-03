import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List
from sqlalchemy import select
from app.core.errors import DomainError, OwnershipViolationError, ResourceNotFoundError
from app.database.router import db_router
from app.database.transactions import atomic_write_transaction, read_only_session
from app.domains.orders.models import OrderModel
from app.domains.payments.models import PaymentModel
from app.domains.payments.repository import PaymentRepository
from app.domains.payments.schemas import PaymentInitiateRequest
from app.messaging.outbox import record_outbox_event


class PaymentService:
    """
    Handles payment attempts without holding long-running database transactions during
    external HTTP calls:
    1. Creates pending payment record & commits transaction.
    2. Processes provider outcome asynchronously or reconciles uncertain states.
    """

    @staticmethod
    def initiate_payment(customer_id: int, order_id: int, req: PaymentInitiateRequest) -> Dict[str, Any]:
        # Phase 1: Short transaction to record INITIATED payment attempt (or return idempotent replay)
        with atomic_write_transaction(shard_key=customer_id) as routed:
            session = routed.session
            existing = PaymentRepository.get_by_idempotency_key(session, req.idempotency_key)
            if existing is not None:
                return {
                    "payment_id": existing.id,
                    "order_id": existing.order_id,
                    "amount_cents": existing.amount_cents,
                    "status": existing.status,
                    "provider_reference": existing.provider_reference,
                    "idempotent_replay": True,
                }

            order = session.get(OrderModel, order_id)
            if not order:
                raise ResourceNotFoundError("Order", order_id)
            if order.customer_id != customer_id:
                raise OwnershipViolationError("Order", order_id)
            if order.status == "PAID":
                raise DomainError("Order is already paid.", code="ORDER_ALREADY_PAID", status_code=409)

            payment = PaymentModel(
                order_id=order.id,
                customer_id=customer_id,
                amount_cents=order.total_cents,
                provider=req.provider,
                provider_reference=f"prov_{uuid.uuid4().hex[:14]}",
                status="INITIATED",
                provider_reported_status="SUCCEEDED" if req.simulate_outcome != "FAILED" else "FAILED",
                idempotency_key=req.idempotency_key,
            )
            session.add(payment)
            session.flush()
            payment_id = payment.id

        # Phase 2: Simulated provider call outside database transaction, followed by state finalization
        with atomic_write_transaction(shard_key=customer_id) as routed2:
            session2 = routed2.session
            payment2 = session2.get(PaymentModel, payment_id)
            order2 = session2.get(OrderModel, order_id)
            if req.simulate_outcome == "SUCCEEDED":
                payment2.status = "SUCCEEDED"
                order2.status = "PAID"
                order2.updated_at = datetime.now(timezone.utc)
                record_outbox_event(
                    session2,
                    aggregate_type="Payment",
                    aggregate_id=str(payment2.id),
                    event_type="PaymentSucceeded",
                    payload={
                        "payment_id": payment2.id,
                        "order_id": order2.id,
                        "customer_id": customer_id,
                        "amount_cents": payment2.amount_cents,
                    },
                )
            elif req.simulate_outcome == "FAILED":
                payment2.status = "FAILED"
                order2.status = "PAYMENT_FAILED"
            else:
                # Leaves payment in INITIATED while provider_reported_status is SUCCEEDED so reconciliation worker can repair it
                payment2.status = "INITIATED"
                payment2.provider_reported_status = "SUCCEEDED"

            session2.flush()
            return {
                "payment_id": payment2.id,
                "order_id": payment2.order_id,
                "amount_cents": payment2.amount_cents,
                "status": payment2.status,
                "provider_reference": payment2.provider_reference,
                "idempotent_replay": False,
            }

    @staticmethod
    def list_order_payments(customer_id: int, order_id: int, actor_role: str = "customer") -> List[Dict[str, Any]]:
        with read_only_session(shard_key=customer_id, force_primary=True) as routed:
            order = routed.session.get(OrderModel, order_id)
            if not order:
                raise ResourceNotFoundError("Order", order_id)
            if actor_role != "admin" and order.customer_id != customer_id:
                raise OwnershipViolationError("Order", order_id)
            payments = PaymentRepository.list_for_order(routed.session, order_id)
            return [
                {
                    "payment_id": p.id,
                    "order_id": p.order_id,
                    "amount_cents": p.amount_cents,
                    "provider": p.provider,
                    "provider_reference": p.provider_reference,
                    "status": p.status,
                    "provider_reported_status": p.provider_reported_status,
                }
                for p in payments
            ]

    @staticmethod
    def list_reconciliation_exceptions() -> List[Dict[str, Any]]:
        exceptions: List[Dict[str, Any]] = []
        for routed in db_router.get_all_shard_sessions(for_write=False):
            try:
                rows = list(
                    routed.session.scalars(
                        select(PaymentModel).where(PaymentModel.status != PaymentModel.provider_reported_status)
                    ).all()
                )
                for p in rows:
                    exceptions.append(
                        {
                            "shard_id": routed.shard_id,
                            "payment_id": p.id,
                            "order_id": p.order_id,
                            "customer_id": p.customer_id,
                            "internal_status": p.status,
                            "provider_reported_status": p.provider_reported_status,
                            "amount_cents": p.amount_cents,
                        }
                    )
            finally:
                routed.session.close()
        return exceptions
