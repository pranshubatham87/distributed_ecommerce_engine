from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from app.database.connection import Base


class PaymentModel(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(Integer, nullable=False, index=True)
    amount_cents = Column(Integer, nullable=False)
    provider = Column(String(64), nullable=False, default="stripe_sim")
    provider_reference = Column(String(128), nullable=True)
    status = Column(String(32), nullable=False, default="INITIATED", index=True)  # INITIATED, SUCCEEDED, FAILED, MISMATCH
    provider_reported_status = Column(String(32), nullable=False, default="SUCCEEDED")
    idempotency_key = Column(String(128), unique=True, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
