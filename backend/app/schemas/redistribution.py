"""Pydantic schemas for Smart Medicine Redistribution workflow."""

from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

TransferStatus = Literal["PENDING", "APPROVED", "REJECTED", "COMPLETED"]


class BatchAllocationItem(BaseModel):
    """Single batch allocation inside a transfer proposal."""

    batch_id: int
    batch_number: str
    expiry_date: date
    days_until_expiry: int
    quantity: int = Field(..., gt=0)
    batch_status: str


class LogisticsEstimate(BaseModel):
    """Simulated inter-facility logistics metadata."""

    is_simulated: bool = True
    distance_km: float
    estimated_transport_hours: float
    transport_days: int
    required_min_shelf_life_days: int
    avg_speed_kmh: float
    handling_buffer_hours: float
    max_distance_km: float


class TransferProposalResponse(BaseModel):
    """Full redistribution proposal representation."""

    id: int
    source_facility_id: int
    source_facility_code: str
    source_facility_name: str
    target_facility_id: int
    target_facility_code: str
    target_facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_category: str
    medicine_unit: str

    batch_id: int | None = None
    batch_number: str | None = None
    batch_expiry_date: date | None = None
    selected_batches: list[BatchAllocationItem] = Field(default_factory=list)

    proposed_quantity: int
    approved_quantity: int | None = None

    distance_km: float
    estimated_transport_hours: float
    is_simulated_logistics: bool = True
    priority_score: float

    receiver_risk_before: str
    receiver_risk_after: str
    donor_stock_before: int
    donor_stock_after: int
    donor_safety_stock: int = 0
    donor_minimum_stock: int = 0
    receiver_stock_before: int
    receiver_stock_after: int
    receiver_safety_stock: int = 0
    receiver_minimum_stock: int = 0

    status: TransferStatus
    explanation: str
    decision_notes: str | None = None
    is_system_generated: bool = True
    approved_at: datetime | None = None
    rejected_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UnmetShortageNotice(BaseModel):
    """Explains why a CRITICAL/HIGH shortage could not receive a transfer recommendation."""

    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_unit: str
    risk_category: str
    current_stock: int
    projected_shortage: int
    reason: str


class GenerateRedistributionResponse(BaseModel):
    """Response from POST /api/v1/redistribution/generate."""

    generated_count: int
    existing_pending_kept: int
    unmet_shortages_count: int
    logistics_config: LogisticsEstimate | dict
    proposals: list[TransferProposalResponse]
    unmet_shortages: list[UnmetShortageNotice] = Field(default_factory=list)


class ApproveProposalRequest(BaseModel):
    """Payload for approving a PENDING transfer proposal."""

    approved_quantity: int | None = Field(default=None, gt=0)
    decision_notes: str | None = Field(default=None, max_length=500)


class RejectProposalRequest(BaseModel):
    """Payload for rejecting a proposal."""

    decision_notes: str | None = Field(default=None, max_length=500)


class CompleteProposalRequest(BaseModel):
    """Optional completion notes when executing an APPROVED transfer."""

    notes: str | None = Field(default=None, max_length=500)


class TransferHistoryResponse(BaseModel):
    """Audit record of completed transfer."""

    id: int
    proposal_id: int
    source_facility_code: str
    target_facility_code: str
    medicine_sku: str
    medicine_name: str
    transferred_quantity: int
    donor_stock_before: int
    donor_stock_after: int
    receiver_stock_before: int
    receiver_stock_after: int
    notes: str | None = None
    completed_at: datetime


class RedistributionSummaryResponse(BaseModel):
    """Aggregate summary metrics for the Smart Redistribution dashboard."""

    pending_count: int
    approved_count: int
    rejected_count: int
    completed_count: int
    critical_shortages_count: int
    high_shortages_count: int
    eligible_donor_facilities_count: int
    potential_units_transferable: int
    completed_units_transferred: int
    unmet_shortages_count: int
    unmet_shortages: list[UnmetShortageNotice] = Field(default_factory=list)
    logistics_assumptions: dict
    recent_history: list[TransferHistoryResponse] = Field(default_factory=list)
