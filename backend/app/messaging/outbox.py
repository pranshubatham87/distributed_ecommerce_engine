import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List
from sqlalchemy import Column, DateTime, Integer, String, Text, select
from sqlalchemy.orm import Session
from app.database.connection import Base


class OutboxEventModel(Base):
    __tablename__ = "outbox_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(String(64), unique=True, nullable=False, index=True)
    aggregate_type = Column(String(64), nullable=False)
    aggregate_id = Column(String(64), nullable=False)
    event_type = Column(String(64), nullable=False)
    schema_version = Column(Integer, nullable=False, default=1)
    payload_json = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="PENDING", index=True)  # PENDING, PUBLISHED, DEAD_LETTER
    retry_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    published_at = Column(DateTime, nullable=True)


class ProcessedEventModel(Base):
    """Tracks consumed event_ids to guarantee idempotent message consumption."""
    __tablename__ = "processed_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(String(64), nullable=False, index=True)
    consumer_name = Column(String(64), nullable=False)
    processed_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


def record_outbox_event(
    session: Session,
    aggregate_type: str,
    aggregate_id: str,
    event_type: str,
    payload: Dict[str, Any],
    schema_version: int = 1,
    event_id: str | None = None,
) -> OutboxEventModel:
    """
    Persists an event inside the caller's active database transaction.
    Guarantees atomicity between business state mutations and event creation.
    """
    evt = OutboxEventModel(
        event_id=event_id or f"evt_{uuid.uuid4().hex}",
        aggregate_type=aggregate_type,
        aggregate_id=str(aggregate_id),
        event_type=event_type,
        schema_version=schema_version,
        payload_json=json.dumps(payload, sort_keys=True),
        status="PENDING",
        retry_count=0,
    )
    session.add(evt)
    return evt


def fetch_pending_outbox_events(session: Session, limit: int = 50) -> List[OutboxEventModel]:
    stmt = (
        select(OutboxEventModel)
        .where(OutboxEventModel.status == "PENDING")
        .order_by(OutboxEventModel.id.asc())
        .limit(limit)
    )
    return list(session.scalars(stmt).all())
