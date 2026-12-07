"""Pydantic schemas for Medicine."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class MedicineBase(BaseModel):
    sku: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=128)
    generic_name: str = Field(..., min_length=2, max_length=128)
    category: str = Field(..., min_length=2, max_length=64)
    unit: str = Field(..., min_length=1, max_length=32)
    storage_temp: str = Field(default="15-25°C Ambient", max_length=48)
    unit_cost: float = Field(default=0.0, ge=0.0)
    is_critical: bool = False


class MedicineCreate(MedicineBase):
    pass


class MedicineResponse(MedicineBase):
    id: int
    created_at: datetime
    total_network_stock: int = 0
    facilities_count: int = 0

    model_config = ConfigDict(from_attributes=True)


class MedicineFacilityStock(BaseModel):
    facility_id: int
    facility_code: str
    facility_name: str
    quantity_on_hand: int
    minimum_stock: int
    safety_stock: int
    reorder_point: int
    max_capacity: int
    stock_status: str


class MedicineDetailResponse(MedicineResponse):
    facility_stocks: list[MedicineFacilityStock] = []
