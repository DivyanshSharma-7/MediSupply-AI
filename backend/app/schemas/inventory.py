"""Pydantic schemas for Inventory and IncomingShipment."""

from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field, model_validator


class IncomingShipmentResponse(BaseModel):
    id: int
    facility_id: int
    facility_code: str | None = None
    facility_name: str | None = None
    medicine_id: int
    medicine_sku: str | None = None
    medicine_name: str | None = None
    medicine_unit: str | None = None
    purchase_order_number: str
    supplier_name: str
    quantity: int
    order_date: date
    expected_delivery_date: date
    actual_delivery_date: date | None = None
    status: str

    model_config = ConfigDict(from_attributes=True)


class InventoryUpdate(BaseModel):
    quantity_on_hand: int | None = Field(default=None, ge=0)
    minimum_stock: int | None = Field(default=None, ge=0)
    safety_stock: int | None = Field(default=None, ge=0)
    reorder_point: int | None = Field(default=None, ge=0)
    max_capacity: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_thresholds(self) -> "InventoryUpdate":
        if (
            self.safety_stock is not None
            and self.minimum_stock is not None
            and self.safety_stock > self.minimum_stock
        ):
            raise ValueError("safety_stock cannot exceed minimum_stock")
        if (
            self.minimum_stock is not None
            and self.max_capacity is not None
            and self.minimum_stock > self.max_capacity
        ):
            raise ValueError("minimum_stock cannot exceed max_capacity")
        return self


class InventoryResponse(BaseModel):
    id: int
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_category: str
    medicine_unit: str
    is_critical: bool
    quantity_on_hand: int
    minimum_stock: int
    safety_stock: int
    reorder_point: int
    max_capacity: int
    stock_status: str
    near_expiry_quantity: int = 0
    incoming_quantity: int = 0
    last_updated: datetime

    model_config = ConfigDict(from_attributes=True)
