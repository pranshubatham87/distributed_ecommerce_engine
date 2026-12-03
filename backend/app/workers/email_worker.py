from sqlalchemy.orm import Session
from app.domains.notifications.models import NotificationModel
from app.messaging.consumers import IdempotentEventConsumer


def _handle_order_created(session: Session, envelope: dict) -> None:
    payload = envelope.get("payload", {})
    customer_id = int(payload["customer_id"])
    order_uid = payload.get("global_order_uid", "unknown")
    total_cents = payload.get("total_cents", 0)
    session.add(
        NotificationModel(
            customer_id=customer_id,
            channel="email",
            subject=f"Order Confirmation: {order_uid}",
            body=f"Your order {order_uid} for {total_cents} cents has been received and inventory is reserved.",
        )
    )


def _handle_payment_succeeded(session: Session, envelope: dict) -> None:
    payload = envelope.get("payload", {})
    customer_id = int(payload["customer_id"])
    order_id = payload.get("order_id")
    session.add(
        NotificationModel(
            customer_id=customer_id,
            channel="email",
            subject=f"Payment Confirmed for Order #{order_id}",
            body=f"Payment of {payload.get('amount_cents', 0)} cents succeeded for Order #{order_id}.",
        )
    )


email_worker_consumer = IdempotentEventConsumer(consumer_name="email_notification_worker")
email_worker_consumer.register_handler("OrderCreated", _handle_order_created)
email_worker_consumer.register_handler("PaymentSucceeded", _handle_payment_succeeded)
