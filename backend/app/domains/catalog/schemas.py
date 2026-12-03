from typing import Optional
from pydantic import BaseModel, Field


class CategoryCreateRequest(BaseModel):
    name: str
    slug: str
    description: str = ""


class ProductCreateRequest(BaseModel):
    sku: str
    name: str
    description: str = ""
    price_cents: int = Field(ge=0)
    category_id: Optional[int] = None
    initial_stock: int = Field(default=0, ge=0)


class ProductUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    price_cents: Optional[int] = Field(default=None, ge=0)
    is_flagged: Optional[bool] = None
    expected_version: int = Field(ge=1, description="Required for optimistic locking check")


class ReviewCreateRequest(BaseModel):
    product_id: int
    rating: int = Field(ge=1, le=5)
    comment: str = ""
