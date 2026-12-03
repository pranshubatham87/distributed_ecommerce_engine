from fastapi import APIRouter, Depends
from app.api.dependencies import require_customer
from app.domains.carts.schemas import CartItemAddRequest, CartItemUpdateRequest
from app.domains.carts.service import CartService

router = APIRouter(tags=["Customer Cart"])


@router.get("/cart")
def get_cart(actor: dict = Depends(require_customer)):
    return CartService.get_cart(actor["user_id"])


@router.post("/cart/items", status_code=201)
def add_cart_item(req: CartItemAddRequest, actor: dict = Depends(require_customer)):
    return CartService.add_item(actor["user_id"], req.product_id, req.quantity)


@router.patch("/cart/items/{item_id}")
def update_cart_item(item_id: int, req: CartItemUpdateRequest, actor: dict = Depends(require_customer)):
    return CartService.update_item_quantity(actor["user_id"], item_id, req.quantity)


@router.delete("/cart/items/{item_id}")
def remove_cart_item(item_id: int, actor: dict = Depends(require_customer)):
    return CartService.remove_item(actor["user_id"], item_id)
