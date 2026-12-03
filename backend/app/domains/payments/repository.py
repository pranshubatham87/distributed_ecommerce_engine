from typing import List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.domains.payments.models import PaymentModel


class PaymentRepository:
    @staticmethod
    def get_by_idempotency_key(session: Session, idempotency_key: str) -> Optional[PaymentModel]:
        return session.scalar(select(PaymentModel).where(PaymentModel.idempotency_key == idempotency_key))

    @staticmethod
    def list_for_order(session: Session, order_id: int) -> List[PaymentModel]:
        return list(
            session.scalars(select(PaymentModel).where(PaymentModel.order_id == order_id).order_by(PaymentModel.id.asc())).all()
        )
