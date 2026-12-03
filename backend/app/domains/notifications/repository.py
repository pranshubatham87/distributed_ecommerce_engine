from typing import List
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.domains.notifications.models import NotificationModel


class NotificationRepository:
    @staticmethod
    def list_for_customer(session: Session, customer_id: int, limit: int = 50) -> List[NotificationModel]:
        return list(
            session.scalars(
                select(NotificationModel)
                .where(NotificationModel.customer_id == customer_id)
                .order_by(NotificationModel.id.desc())
                .limit(limit)
            ).all()
        )
