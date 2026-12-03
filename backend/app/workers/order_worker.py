from sqlalchemy.orm import Session
from app.messaging.consumers import IdempotentEventConsumer

order_state_worker = IdempotentEventConsumer(consumer_name="order_workflow_worker")


def _handle_order_cancelled(session: Session, envelope: dict) -> None:
    payload = envelope.get("payload", {})
    # Idempotently logs cancellation notification for customer
    from app.domains.notifications.models import NotificationModel
    session.add(
        NotificationModel(
            customer_id=int(payload["customer_id"]),
            channel="email",
            subject=f"Order Cancelled: {payload.get('global_order_uid')}",
            body=f"Order {payload.get('global_order_uid')} has been cancelled and reserved inventory released.",
        )
    )


order_state_worker.register_handler("OrderCancelled", _handle_order_cancelled)
