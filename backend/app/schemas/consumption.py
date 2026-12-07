"""Pydantic schemas for ConsumptionHistory."""

from datetime import date
from pydantic import BaseModel, ConfigDict, Field


class ConsumptionCreate(BaseModel):
    facility_id: int = Field(..., gt=0)
    medicine_id: int = Field(..., gt=0)
    date: date
    quantity_consumed: int = Field(..., ge=0)
    patient_admissions: int | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=255)


class ConsumptionRecordResponse(BaseModel):
    id: int
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_unit: str
    date: date
    quantity_consumed: int
    patient_admissions: int | None = None
    notes: str | None = None

    model_config = ConfigDict(from_attributes=True)


class ConsumptionSummaryStats(BaseModel):
    days_count: int
    total_consumed: int
    average_daily: float
    min_daily: int
    max_daily: int


class ConsumptionHistoryResponse(BaseModel):
    summary: ConsumptionSummaryStats
    records: list[ConsumptionRecordResponse]
