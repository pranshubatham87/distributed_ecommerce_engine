from typing import List, Optional
from pydantic import BaseModel, Field


class CheckoutItemInput(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=100)


class CheckoutQuoteRequest(BaseModel):
    items: Optional[List[CheckoutItemInput]] = None


class CheckoutCreateRequest(BaseModel):
    idempotency_key: str = Field(min_length=4, max_length=128)
    shipping_address: str = "221B Dashashwamedh Ghat Road, Varanasi, UP 221001"
    items: Optional[List[CheckoutItemInput]] = None


class FulfilmentUpdateRequest(BaseModel):
    fulfilment_status: str = Field(pattern="^(PACKED|DISPATCHED|DELIVERED)$")
