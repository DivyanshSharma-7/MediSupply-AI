"""Pydantic schemas for Intelligent Procurement Suggestions."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

ProcurementPriority = Literal["URGENT", "HIGH", "MEDIUM", "LOW"]
ProcurementStatus = Literal["PENDING", "APPROVED", "REJECTED"]


class ProcurementSuggestionResponse(BaseModel):
    """Procurement suggestion item with stock projection, simulated pricing, and review status."""

    id: int
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_category: str
    medicine_unit: str
    is_critical_medicine: bool

    current_stock: int
    safety_stock: int
    minimum_stock: int
    reorder_point: int
    max_capacity: int
    forecast_daily_demand: float
    days_of_stock_remaining: float | None = None
    stockout_risk: str

    incoming_shipments_qty: int
    active_transfers_in_qty: int
    lead_time_days: int
    target_coverage_days: int
    target_stock_level: int

    recommended_quantity: int
    approved_quantity: int | None = None
    estimated_unit_cost: float
    estimated_total_cost: float
    is_simulated_pricing: bool = True
    is_simulated_lead_time: bool = True

    expected_stock_before_procurement: int
    expected_stock_after_procurement: int

    priority: ProcurementPriority
    priority_score: float
    status: ProcurementStatus
    explanation: str
    decision_notes: str | None = None
    approved_at: datetime | None = None
    rejected_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class GenerateProcurementResponse(BaseModel):
    """Response from POST /api/v1/procurement/generate."""

    generated_count: int
    existing_approved_kept: int
    simulated_assumptions: dict
    suggestions: list[ProcurementSuggestionResponse]


class ApproveProcurementRequest(BaseModel):
    """Payload for approving a PENDING procurement suggestion."""

    approved_quantity: int | None = Field(default=None, gt=0)
    decision_notes: str | None = Field(default=None, max_length=500)


class RejectProcurementRequest(BaseModel):
    """Payload for rejecting a procurement suggestion."""

    decision_notes: str | None = Field(default=None, max_length=500)


class ProcurementSummaryResponse(BaseModel):
    """Aggregate KPI summary for Procurement Suggestions."""

    total_suggestions: int
    pending_count: int
    approved_count: int
    rejected_count: int
    urgent_count: int
    high_count: int
    medium_count: int
    low_count: int
    total_recommended_units: int
    total_estimated_cost: float
    approved_estimated_cost: float
    simulated_assumptions: dict
