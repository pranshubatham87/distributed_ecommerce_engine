from typing import Optional
from fastapi import APIRouter, Depends, Query
from app.api.dependencies import require_customer
from app.domains.orders.schemas import CheckoutCreateRequest, CheckoutQuoteRequest
from app.domains.orders.service import OrderService

router = APIRouter(tags=["Checkout & Orders"])


@router.post("/checkout/quote")
def checkout_quote(req: CheckoutQuoteRequest, actor: dict = Depends(require_customer)):
    return OrderService.quote_checkout(actor["user_id"], req)


@router.post("/checkout", status_code=201)
def checkout_create_order(req: CheckoutCreateRequest, actor: dict = Depends(require_customer)):
    return OrderService.create_order_checkout(actor["user_id"], req)


@router.get("/orders")
def list_my_orders(
    cursor: Optional[int] = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    actor: dict = Depends(require_customer),
):
    return OrderService.list_customer_orders(actor["user_id"], cursor_id=cursor, limit=limit)


@router.get("/orders/{order_id}")
def get_my_order(order_id: int, actor: dict = Depends(require_customer)):
    return OrderService.get_customer_order(actor["user_id"], order_id, actor_role=actor["role"])


@router.post("/orders/{order_id}/cancel")
def cancel_my_order(order_id: int, actor: dict = Depends(require_customer)):
    return OrderService.cancel_order(actor["user_id"], order_id, actor_role=actor["role"])
