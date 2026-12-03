from typing import Any, Dict, List
from app.database.transactions import read_only_session
from app.domains.notifications.repository import NotificationRepository


class NotificationService:
    @staticmethod
    def list_notifications(customer_id: int) -> List[Dict[str, Any]]:
        with read_only_session(shard_key=customer_id, force_primary=True) as routed:
            rows = NotificationRepository.list_for_customer(routed.session, customer_id)
            return [
                {
                    "id": n.id,
                    "customer_id": n.customer_id,
                    "channel": n.channel,
                    "subject": n.subject,
                    "body": n.body,
                    "is_read": n.is_read,
                    "created_at": n.created_at.isoformat() if n.created_at else None,
                }
                for n in rows
            ]
