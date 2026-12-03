from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from app.database.connection import Base


class InventoryModel(Base):
    __tablename__ = "inventory"

    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    stock = Column(Integer, nullable=False, default=0)
    reserved = Column(Integer, nullable=False, default=0)
    version = Column(Integer, nullable=False, default=1)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class StockReservationModel(Base):
    __tablename__ = "stock_reservations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    reservation_uid = Column(String(64), unique=True, nullable=False, index=True)
    order_uid = Column(String(64), nullable=False, index=True)
    product_id = Column(Integer, nullable=False, index=True)
    quantity = Column(Integer, nullable=False)
    status = Column(String(32), nullable=False, default="RESERVED")  # RESERVED, CONFIRMED, RELEASED
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
