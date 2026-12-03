from pydantic import BaseModel, Field


class StockAdjustRequest(BaseModel):
    stock_delta: int = Field(description="Positive or negative adjustment to available stock")
