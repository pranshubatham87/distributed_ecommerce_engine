from datetime import datetime, timezone
from typing import Any, Dict
from sqlalchemy import select
from app.database.router import db_router
from app.database.transactions import atomic_write_transaction
from app.domains.orders.models import OrderModel
from app.domains.payments.models import PaymentModel
from app.messaging.outbox import record_outbox_event


class ReconciliationWorker:
    """
    Repairs inconsistent workflow states between internal payment records,
    provider-reported statuses, and stuck PENDING_PAYMENT orders.
    """

    @staticmethod
    def reconcile_order(order_id: int) -> Dict[str, Any]:
        for shard_id in ("shard_A", "shard_B"):
            with atomic_write_transaction(explicit_shard_id=shard_id) as routed:
                session = routed.session
                order = session.get(OrderModel, order_id)
                if not order:
                    continue
                payments = list(
                    session.scalars(select(PaymentModel).where(PaymentModel.order_id == order_id)).all()
                )
                repaired = 0
                for p in payments:
                    if p.status != p.provider_reported_status:
                        p.status = p.provider_reported_status
                        p.updated_at = datetime.now(timezone.utc)
                        if p.provider_reported_status == "SUCCEEDED" and order.status != "PAID":
                            order.status = "PAID"
                            order.updated_at = datetime.now(timezone.utc)
                            record_outbox_event(
                                session,
                                aggregate_type="Order",
                                aggregate_id=order.global_order_uid,
                                event_type="OrderReconciledPaid",
                                payload={"order_id": order.id, "payment_id": p.id},
                            )
                        repaired += 1
                return {
                    "shard_id": shard_id,
                    "order_id": order.id,
                    "order_status": order.status,
                    "repaired_payments": repaired,
                }
        return {"order_id": order_id, "order_status": "NOT_FOUND", "repaired_payments": 0}

    @staticmethod
    def reconcile_all_shards() -> Dict[str, Any]:
        total_repaired = 0
        for routed in db_router.get_all_shard_sessions(for_write=True):
            session = routed.session
            try:
                mismatched = list(
                    session.scalars(
                        select(PaymentModel).where(PaymentModel.status != PaymentModel.provider_reported_status)
                    ).all()
                )
                for p in mismatched:
                    p.status = p.provider_reported_status
                    order = session.get(OrderModel, p.order_id)
                    if order and p.provider_reported_status == "SUCCEEDED":
                        order.status = "PAID"
                    total_repaired += 1
                session.commit()
            finally:
                session.close()
        return {"total_repaired": total_repaired}


reconciliation_worker = ReconciliationWorker()
