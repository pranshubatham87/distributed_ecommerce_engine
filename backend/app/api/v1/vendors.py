from fastapi import APIRouter, Depends
from app.api.dependencies import require_vendor
from app.domains.catalog.schemas import ProductCreateRequest, ProductUpdateRequest
from app.domains.catalog.service import CatalogService
from app.domains.identity.schemas import VendorProfileUpdateRequest
from app.domains.identity.service import IdentityService
from app.domains.inventory.schemas import StockAdjustRequest
from app.domains.inventory.service import InventoryService
from app.domains.orders.schemas import FulfilmentUpdateRequest
from app.domains.orders.service import OrderService

router = APIRouter(tags=["Vendor Operations"])


def _resolve_vendor_id(actor: dict) -> int:
    profile = IdentityService.get_vendor_profile_by_user(actor["user_id"])
    return int(profile["id"])


@router.get("/vendor/profile")
def get_vendor_profile(actor: dict = Depends(require_vendor)):
    return IdentityService.get_vendor_profile_by_user(actor["user_id"])


@router.patch("/vendor/profile")
def update_vendor_profile(req: VendorProfileUpdateRequest, actor: dict = Depends(require_vendor)):
    return IdentityService.update_vendor_profile(actor["user_id"], req)


@router.post("/vendor/products", status_code=201)
def create_vendor_product(req: ProductCreateRequest, actor: dict = Depends(require_vendor)):
    vendor_id = _resolve_vendor_id(actor)
    return CatalogService.create_product(vendor_id=vendor_id, req=req)


@router.get("/vendor/products")
def list_vendor_products(actor: dict = Depends(require_vendor)):
    vendor_id = _resolve_vendor_id(actor)
    return CatalogService.list_products_cursor(vendor_id=vendor_id, limit=100)


@router.patch("/vendor/products/{product_id}")
def update_vendor_product(product_id: int, req: ProductUpdateRequest, actor: dict = Depends(require_vendor)):
    vendor_id = _resolve_vendor_id(actor)
    return CatalogService.update_product_optimistic(
        actor_vendor_id=vendor_id,
        actor_role=actor["role"],
        product_id=product_id,
        req=req,
    )


@router.delete("/vendor/products/{product_id}")
def archive_vendor_product(product_id: int, actor: dict = Depends(require_vendor)):
    vendor_id = _resolve_vendor_id(actor)
    return CatalogService.archive_product(vendor_id, actor["role"], product_id)


@router.get("/vendor/inventory")
def get_vendor_inventory(actor: dict = Depends(require_vendor)):
    vendor_id = _resolve_vendor_id(actor)
    return {"inventory": InventoryService.list_vendor_inventory(vendor_id)}


@router.patch("/vendor/inventory/{product_id}")
def adjust_vendor_inventory(product_id: int, req: StockAdjustRequest, actor: dict = Depends(require_vendor)):
    vendor_id = _resolve_vendor_id(actor)
    return InventoryService.adjust_stock(vendor_id, actor["role"], product_id, req.stock_delta)


@router.get("/vendor/orders")
def list_vendor_orders(actor: dict = Depends(require_vendor)):
    vendor_id = _resolve_vendor_id(actor)
    return {"items": OrderService.list_vendor_order_items(vendor_id)}


@router.get("/vendor/orders/{order_id}")
def get_vendor_order_detail(order_id: int, actor: dict = Depends(require_vendor)):
    vendor_id = _resolve_vendor_id(actor)
    items = [i for i in OrderService.list_vendor_order_items(vendor_id) if i["order_id"] == order_id]
    return {"order_id": order_id, "vendor_items": items}


@router.post("/vendor/orders/{order_id}/fulfilment")
def update_vendor_fulfilment(order_id: int, req: FulfilmentUpdateRequest, actor: dict = Depends(require_vendor)):
    vendor_id = _resolve_vendor_id(actor)
    return OrderService.update_vendor_fulfilment(vendor_id, actor["role"], order_id, req.fulfilment_status)


@router.get("/vendor/reports/sales")
def get_vendor_sales_report(actor: dict = Depends(require_vendor)):
    vendor_id = _resolve_vendor_id(actor)
    items = OrderService.list_vendor_order_items(vendor_id)
    gross_revenue_cents = sum(i["quantity"] * i["unit_price_cents"] for i in items)
    delivered_count = sum(1 for i in items if i["fulfilment_status"] == "DELIVERED")
    return {
        "vendor_id": vendor_id,
        "total_order_lines": len(items),
        "delivered_lines": delivered_count,
        "gross_revenue_cents": gross_revenue_cents,
    }
