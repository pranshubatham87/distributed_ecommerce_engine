from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from app.domains.carts.models import CartModel


class CartRepository:
    @staticmethod
    def get_or_create_cart(session: Session, customer_id: int) -> CartModel:
        cart = session.scalar(
            select(CartModel)
            .options(selectinload(CartModel.items))
            .where(CartModel.customer_id == customer_id)
        )
        if not cart:
            cart = CartModel(customer_id=customer_id)
            session.add(cart)
            session.flush()
        return cart
