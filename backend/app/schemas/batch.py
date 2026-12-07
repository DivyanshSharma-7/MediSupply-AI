"""Pydantic schemas for MedicineBatch."""

from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

BatchStatus = Literal["active", "near_expiry", "expired", "quarantined", "depleted"]


class BatchCreate(BaseModel):
    facility_id: int = Field(..., gt=0)
    medicine_id: int = Field(..., gt=0)
    batch_number: str = Field(..., min_length=2, max_length=64)
    quantity: int = Field(..., ge=0)
    manufacture_date: date
    expiry_date: date
    supplier_name: str = Field(..., min_length=2, max_length=128)
    status: BatchStatus = "active"

    @model_validator(mode="after")
    def validate_dates(self) -> "BatchCreate":
        if self.expiry_date <= self.manufacture_date:
            raise ValueError("expiry_date must be after manufacture_date")
        return self


class BatchResponse(BaseModel):
    id: int
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_unit: str
    batch_number: str
    quantity: int
    manufacture_date: date
    expiry_date: date
    days_until_expiry: int
    supplier_name: str
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
