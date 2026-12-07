"""Pydantic schemas for HealthcareFacility."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class FacilityBase(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=160)
    facility_type: str = Field(..., min_length=2, max_length=64)
    city: str = Field(..., min_length=2, max_length=64)
    region: str = Field(..., min_length=2, max_length=64)
    bed_capacity: int = Field(..., gt=0)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    contact_email: str | None = Field(default=None, max_length=128)


class FacilityCreate(FacilityBase):
    pass


class FacilitySummary(FacilityBase):
    id: int
    created_at: datetime
    total_skus: int = 0
    total_units: int = 0
    critical_stock_count: int = 0
    low_stock_count: int = 0
    near_expiry_batches_count: int = 0
    incoming_shipments_count: int = 0

    model_config = ConfigDict(from_attributes=True)
