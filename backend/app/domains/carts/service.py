from typing import Any, Dict
from app.core.errors import ResourceNotFoundError
from app.database.transactions import atomic_write_transaction, read_only_session
from app.domains.carts.models import CartItemModel
from app.domains.carts.repository import CartRepository
from app.domains.catalog.models import ProductModel


class CartService:
    """
    Manages customer shopping carts on the customer's assigned database shard.
    """

    @staticmethod
    def get_cart(customer_id: int) -> Dict[str, Any]:
        with read_only_session(shard_key=customer_id, force_primary=True) as routed:
            session = routed.session
            cart = CartRepository.get_or_create_cart(session, customer_id)
            items_out = []
            subtotal_cents = 0
            for item in cart.items:
                prod = session.get(ProductModel, item.product_id)
                unit_price = prod.price_cents if prod else 0
                line_total = unit_price * item.quantity
                subtotal_cents += line_total
                items_out.append(
                    {
                        "id": item.id,
                        "product_id": item.product_id,
                        "product_name": prod.name if prod else f"Product #{item.product_id}",
                        "unit_price_cents": unit_price,
                        "quantity": item.quantity,
                        "line_total_cents": line_total,
                    }
                )
            return {
                "customer_id": customer_id,
                "shard_id": routed.shard_id,
                "items": items_out,
                "subtotal_cents": subtotal_cents,
            }

    @staticmethod
    def add_item(customer_id: int, product_id: int, quantity: int) -> Dict[str, Any]:
        with atomic_write_transaction(shard_key=customer_id) as routed:
            session = routed.session
            prod = session.get(ProductModel, product_id)
            if not prod or prod.is_archived:
                raise ResourceNotFoundError("Product", product_id)
            cart = CartRepository.get_or_create_cart(session, customer_id)
            for existing in cart.items:
                if existing.product_id == product_id:
                    existing.quantity += quantity
                    session.flush()
                    break
            else:
                session.add(CartItemModel(cart_id=cart.id, product_id=product_id, quantity=quantity))
                session.flush()
        return CartService.get_cart(customer_id)

    @staticmethod
    def update_item_quantity(customer_id: int, item_id: int, quantity: int) -> Dict[str, Any]:
        with atomic_write_transaction(shard_key=customer_id) as routed:
            cart = CartRepository.get_or_create_cart(routed.session, customer_id)
            target = next((i for i in cart.items if i.id == item_id), None)
            if not target:
                raise ResourceNotFoundError("CartItem", item_id)
            target.quantity = quantity
        return CartService.get_cart(customer_id)

    @staticmethod
    def remove_item(customer_id: int, item_id: int) -> Dict[str, Any]:
        with atomic_write_transaction(shard_key=customer_id) as routed:
            cart = CartRepository.get_or_create_cart(routed.session, customer_id)
            target = next((i for i in cart.items if i.id == item_id), None)
            if not target:
                raise ResourceNotFoundError("CartItem", item_id)
            routed.session.delete(target)
        return CartService.get_cart(customer_id)
