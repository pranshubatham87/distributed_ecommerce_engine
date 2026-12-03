from pydantic import BaseModel


class NotificationResponse(BaseModel):
    id: int
    customer_id: int
    channel: str
    subject: str
    body: str
    is_read: bool
