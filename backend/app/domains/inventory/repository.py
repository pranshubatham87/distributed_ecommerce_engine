from typing import Optional
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from app.domains.inventory.models import InventoryModel


class InventoryRepository:
    @staticmethod
    def lock_inventory_row_for_update(session: Session, product_id: int) -> Optional[InventoryModel]:
        """
        Pessimistic Locking:
        Issues `SELECT ... FOR UPDATE` on the inventory row so concurrent transactions
        attempting to reserve the last unit serialize safely.
        """
        stmt = (
            select(InventoryModel)
            .where(InventoryModel.product_id == product_id)
            .with_for_update()
        )
        return session.scalar(stmt)

    @staticmethod
    def atomic_decrement_stock(session: Session, product_id: int, quantity: int) -> bool:
        """
        Atomic conditional UPDATE preventing stock from ever going negative:
        UPDATE inventory
        SET stock = stock - :quantity,
            reserved = reserved + :quantity,
            version = version + 1
        WHERE product_id = :product_id AND stock >= :quantity
        """
        if quantity <= 0:
            raise ValueError("Reservation quantity must be strictly positive")
        stmt = (
            update(InventoryModel)
            .where(
                InventoryModel.product_id == product_id,
                InventoryModel.stock >= quantity,
            )
            .values(
                stock=InventoryModel.stock - quantity,
                reserved=InventoryModel.reserved + quantity,
                version=InventoryModel.version + 1,
            )
        )
        result = session.execute(stmt)
        return (result.rowcount or 0) == 1

    @staticmethod
    def atomic_release_stock(session: Session, product_id: int, quantity: int) -> bool:
        stmt = (
            update(InventoryModel)
            .where(
                InventoryModel.product_id == product_id,
                InventoryModel.reserved >= quantity,
            )
            .values(
                stock=InventoryModel.stock + quantity,
                reserved=InventoryModel.reserved - quantity,
                version=InventoryModel.version + 1,
            )
        )
        result = session.execute(stmt)
        return (result.rowcount or 0) == 1
