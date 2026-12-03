from pydantic import BaseModel, Field


class PaymentInitiateRequest(BaseModel):
    idempotency_key: str = Field(min_length=4, max_length=128)
    provider: str = "stripe_sim"
    simulate_outcome: str = Field(default="SUCCEEDED", pattern="^(SUCCEEDED|FAILED|PENDING_UNCERTAIN)$")
