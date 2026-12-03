from typing import Optional
from fastapi import APIRouter, Depends, Query
from app.api.dependencies import require_customer
from app.domains.catalog.schemas import ReviewCreateRequest
from app.domains.catalog.service import CatalogService
from app.domains.identity.service import IdentityService

router = APIRouter(tags=["Public Catalog & Reviews"])


@router.get("/products")
def list_products(
    cursor: Optional[int] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    category_id: Optional[int] = Query(default=None),
    vendor_id: Optional[int] = Query(default=None),
):
    return CatalogService.list_products_cursor(
        cursor_id=cursor,
        limit=limit,
        category_id=category_id,
        vendor_id=vendor_id,
    )


@router.get("/products/{product_id}")
def get_product(product_id: int):
    return CatalogService.get_product(product_id)


@router.get("/categories")
def list_categories():
    return {"categories": CatalogService.list_categories()}


@router.get("/vendors/{vendor_id}")
def get_public_vendor(vendor_id: int):
    return IdentityService.get_public_vendor(vendor_id)


@router.get("/search")
def search_catalog(
    q: str = Query(..., min_length=1),
    cursor: Optional[int] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
):
    return CatalogService.list_products_cursor(cursor_id=cursor, limit=limit, search_query=q)


@router.post("/reviews", status_code=201)
def create_review(req: ReviewCreateRequest, actor: dict = Depends(require_customer)):
    return CatalogService.create_review(actor["user_id"], req)
