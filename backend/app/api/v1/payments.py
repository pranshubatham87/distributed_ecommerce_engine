from fastapi import APIRouter, Depends
from app.api.dependencies import require_customer
from app.domains.payments.schemas import PaymentInitiateRequest
from app.domains.payments.service import PaymentService

router = APIRouter(tags=["Payments"])


@router.post("/orders/{order_id}/payments", status_code=201)
def initiate_order_payment(order_id: int, req: PaymentInitiateRequest, actor: dict = Depends(require_customer)):
    return PaymentService.initiate_payment(actor["user_id"], order_id, req)


@router.get("/orders/{order_id}/payments")
def list_order_payments(order_id: int, actor: dict = Depends(require_customer)):
    return {"payments": PaymentService.list_order_payments(actor["user_id"], order_id, actor_role=actor["role"])}
