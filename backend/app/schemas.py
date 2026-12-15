"""Request and response shapes for the admin API."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str
    password: str


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str


class UserOut(BaseModel):
    username: str
    role: str


class ProductIn(BaseModel):
    sku: str
    name: str
    category: str
    size: str
    color: str
    price: float = Field(gt=0)
    quantity_on_hand: int = Field(default=0, ge=0)
    reorder_level: int = Field(default=0, ge=0)
    location: str = "Central Warehouse"


class ProductUpdate(BaseModel):
    sku: Optional[str] = None
    name: Optional[str] = None
    category: Optional[str] = None
    size: Optional[str] = None
    color: Optional[str] = None
    price: Optional[float] = Field(default=None, gt=0)


class ProductOut(BaseModel):
    id: int
    sku: str
    name: str
    category: str
    size: str
    color: str
    price: float
    inventory_id: Optional[int] = None
    quantity_on_hand: int
    reorder_level: int
    location: str
    low_stock: bool


class InventoryIn(BaseModel):
    product_id: int
    quantity_on_hand: int = Field(ge=0)
    reorder_level: int = Field(default=0, ge=0)
    location: str = "Central Warehouse"


class InventoryUpdate(BaseModel):
    quantity_on_hand: Optional[int] = Field(default=None, ge=0)
    reorder_level: Optional[int] = Field(default=None, ge=0)
    location: Optional[str] = None


class InventoryOut(BaseModel):
    id: int
    product_id: int
    sku: str
    name: str
    quantity_on_hand: int
    reorder_level: int
    location: str
    updated_at: datetime


class SaleCreate(BaseModel):
    product_id: int
    quantity: int = Field(gt=0)
    channel: str = "store"


class SaleUpdate(BaseModel):
    quantity: Optional[int] = Field(default=None, gt=0)
    channel: Optional[str] = None
    unit_price: Optional[float] = Field(default=None, gt=0)


class SaleOut(BaseModel):
    id: int
    product_id: int
    sku: str
    name: str
    quantity: int
    unit_price: float
    channel: str
    sold_at: datetime


class SummaryOut(BaseModel):
    product_count: int
    units_on_hand: int
    low_stock_count: int
    units_sold: int
    revenue: float


class ImportResult(BaseModel):
    rows: int


class AskIn(BaseModel):
    message: str = Field(min_length=1, max_length=500)


class AskOut(BaseModel):
    reply: str
