"""Request and response shapes for the admin API."""

from datetime import datetime

from pydantic import BaseModel, Field


class ProductOut(BaseModel):
    id: int
    sku: str
    name: str
    category: str
    size: str
    color: str
    price: float
    quantity_on_hand: int
    reorder_level: int
    location: str
    low_stock: bool

    model_config = {"from_attributes": True}


class SaleCreate(BaseModel):
    product_id: int
    quantity: int = Field(gt=0)
    channel: str = "store"


class SaleOut(BaseModel):
    id: int
    product_id: int
    sku: str
    name: str
    quantity: int
    unit_price: float
    channel: str
    sold_at: datetime


class StockAdjust(BaseModel):
    quantity_on_hand: int = Field(ge=0)


class SummaryOut(BaseModel):
    product_count: int
    units_on_hand: int
    low_stock_count: int
    units_sold: int
    revenue: float
