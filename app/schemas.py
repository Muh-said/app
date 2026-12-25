from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class OTPRequest(BaseModel):
    phone: str


class OTPVerify(BaseModel):
    phone: str
    code: str = Field(min_length=6, max_length=6)


class OTPResponse(BaseModel):
    sent: bool
    dev_otp: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str


class AdminLogin(BaseModel):
    username: str
    password: str


class CourierLogin(BaseModel):
    phone: str
    password: str


class CourierCreate(BaseModel):
    name: str
    phone: str
    password: str = Field(min_length=8)


class UserCreate(BaseModel):
    name: str
    phone: str
    password: str = Field(min_length=8)


class ProductCreate(BaseModel):
    name: str
    audience: str = "all"
    prices: dict[str, int]
    image_asset: str = ""
    accent: int = 0xFFA58B67


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    audience: str
    prices: dict[str, int]
    image_asset: str
    accent: int
    is_available: bool
    view_count: int


class OrderCreate(BaseModel):
    items: list[dict[str, Any]]
    delivery: bool = True
    delivery_lat: float | None = None
    delivery_lng: float | None = None


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    buyer_phone: str
    courier_id: int | None
    status: str
    items: list[dict[str, Any]]
    delivery_lat: float | None
    delivery_lng: float | None
    created_at: datetime
    arrived_at: datetime | None


class StatusUpdate(BaseModel):
    status: str


class CourierLocationIn(BaseModel):
    order_id: int
    latitude: float
    longitude: float


class CourierLocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    order_id: int
    latitude: float
    longitude: float
    updated_at: datetime


class AdminUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    phone: str
    role: str
    is_active: bool
    created_at: datetime


class AnalyticsOut(BaseModel):
    users: int
    orders: int
    products: int
    top_products: list[dict[str, Any]]
