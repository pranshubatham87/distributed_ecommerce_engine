from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from app.database.connection import Base


class OrderModel(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    global_order_uid = Column(String(64), unique=True, nullable=False, index=True)
    customer_id = Column(Integer, nullable=False, index=True)
    shard_id = Column(String(32), nullable=False)
    status = Column(String(32), nullable=False, default="PENDING_PAYMENT", index=True)
    total_cents = Column(Integer, nullable=False)
    idempotency_key = Column(String(128), unique=True, nullable=False, index=True)
    shipping_address = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    items = relationship("OrderItemModel", back_populates="order", cascade="all, delete-orphan")


class OrderItemModel(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = Column(Integer, nullable=False)
    vendor_id = Column(Integer, nullable=False, index=True)
    product_name = Column(String(255), nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price_cents = Column(Integer, nullable=False)
    fulfilment_status = Column(String(32), nullable=False, default="PENDING")  # PENDING, PACKED, DISPATCHED, DELIVERED

    order = relationship("OrderModel", back_populates="items")


class OrderEventPartitionedModel(Base):
    """
    Represents historical order events partitioned by month in PostgreSQL
    (e.g., 2026-09, 2026-10, 2026-11) for partition pruning and retention.
    """
    __tablename__ = "order_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(String(64), unique=True, nullable=False, index=True)
    order_uid = Column(String(64), nullable=False, index=True)
    customer_id = Column(Integer, nullable=False, index=True)
    partition_month = Column(String(7), nullable=False, index=True)  # YYYY-MM partition key
    event_type = Column(String(64), nullable=False)
    payload_json = Column(Text, nullable=False)
    occurred_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)


class IdempotencyRecordModel(Base):
    __tablename__ = "idempotency_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    idempotency_key = Column(String(128), unique=True, nullable=False, index=True)
    customer_id = Column(Integer, nullable=False, index=True)
    operation = Column(String(64), nullable=False)
    request_hash = Column(String(64), nullable=False)
    response_json = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
