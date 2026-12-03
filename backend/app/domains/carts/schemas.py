from pydantic import BaseModel, Field


class CartItemAddRequest(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=100)


class CartItemUpdateRequest(BaseModel):
    quantity: int = Field(ge=1, le=100)
