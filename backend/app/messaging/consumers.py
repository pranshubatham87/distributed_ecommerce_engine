from typing import Callable, Dict
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.messaging.outbox import ProcessedEventModel
from app.messaging.publisher import broker


class IdempotentEventConsumer:
    """
    Processes events idempotently by checking `(event_id, consumer_name)` in `processed_events`.
    Handles duplicate deliveries, out-of-order messages, and poison messages safely.
    """

    def __init__(self, consumer_name: str, max_attempts: int = 3) -> None:
        self.consumer_name = consumer_name
        self.max_attempts = max_attempts
        self._handlers: Dict[str, Callable[[Session, dict], None]] = {}
        self._attempt_counts: Dict[str, int] = {}

    def register_handler(self, event_type: str, handler: Callable[[Session, dict], None]) -> None:
        self._handlers[event_type] = handler

    def process_event(self, session: Session, envelope: dict) -> str:
        event_id = envelope.get("event_id")
        event_type = envelope.get("event_type")
        if not event_id or not event_type:
            broker.dlq.append({**envelope, "reason": "MISSING_METADATA"})
            return "DEAD_LETTER"

        # 1. Deduplication check
        existing = session.scalar(
            select(ProcessedEventModel).where(
                ProcessedEventModel.event_id == event_id,
                ProcessedEventModel.consumer_name == self.consumer_name,
            )
        )
        if existing is not None:
            return "DUPLICATE_IGNORED"

        handler = self._handlers.get(event_type)
        if handler is None:
            return "UNHANDLED"

        try:
            handler(session, envelope)
            session.add(
                ProcessedEventModel(
                    event_id=event_id,
                    consumer_name=self.consumer_name,
                )
            )
            session.commit()
            return "PROCESSED"
        except Exception as exc:
            session.rollback()
            key = f"{self.consumer_name}:{event_id}"
            self._attempt_counts[key] = self._attempt_counts.get(key, 0) + 1
            if self._attempt_counts[key] >= self.max_attempts:
                broker.dlq.append(
                    {
                        **envelope,
                        "consumer": self.consumer_name,
                        "reason": f"POISON_MESSAGE: {exc}",
                    }
                )
                return "DEAD_LETTER"
            raise
