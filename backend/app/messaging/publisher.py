import json
from datetime import datetime, timezone
from typing import Callable, Dict, List
from sqlalchemy.orm import Session
from app.messaging.outbox import OutboxEventModel, fetch_pending_outbox_events


class InMemoryBroker:
    """
    Lightweight broker abstraction used when RabbitMQ is not attached (or during unit/integration tests)
    with full support for queues, dead-letter queues (DLQ), and failure simulation.
    """

    def __init__(self) -> None:
        self.queues: Dict[str, List[dict]] = {}
        self.dlq: List[dict] = []
        self.fail_publish: bool = False

    def publish(self, routing_key: str, message: dict) -> None:
        if self.fail_publish:
            raise ConnectionError("Simulated broker publish failure")
        self.queues.setdefault(routing_key, []).append(message)

    def drain_queue(self, routing_key: str) -> List[dict]:
        msgs = list(self.queues.get(routing_key, []))
        self.queues[routing_key] = []
        return msgs


broker = InMemoryBroker()


class OutboxPublisher:
    """
    Polls committed `outbox_events` rows from each shard primary and publishes them
    to RabbitMQ / broker with bounded retries and dead-letter escalation.
    """

    def __init__(self, max_retries: int = 5) -> None:
        self.max_retries = max_retries

    def publish_pending_batch(self, session: Session, limit: int = 50) -> Dict[str, int]:
        events = fetch_pending_outbox_events(session, limit=limit)
        published = 0
        failed = 0
        dead_lettered = 0

        for evt in events:
            envelope = {
                "event_id": evt.event_id,
                "aggregate_type": evt.aggregate_type,
                "aggregate_id": evt.aggregate_id,
                "event_type": evt.event_type,
                "schema_version": evt.schema_version,
                "payload": json.loads(evt.payload_json),
                "created_at": evt.created_at.isoformat() if evt.created_at else None,
            }
            try:
                broker.publish(evt.event_type, envelope)
                evt.status = "PUBLISHED"
                evt.published_at = datetime.now(timezone.utc)
                published += 1
            except Exception as exc:
                evt.retry_count += 1
                failed += 1
                if evt.retry_count >= self.max_retries:
                    evt.status = "DEAD_LETTER"
                    broker.dlq.append({**envelope, "error": str(exc)})
                    dead_lettered += 1

        session.commit()
        return {"published": published, "failed": failed, "dead_lettered": dead_lettered}


outbox_publisher = OutboxPublisher()
