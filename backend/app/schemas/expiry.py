"""Pydantic schemas for medicine expiry monitoring, FEFO ordering, and wastage prediction."""

from datetime import date
from typing import Literal
from pydantic import BaseModel, Field

ExpiryRiskCategory = Literal["EXPIRED", "CRITICAL", "HIGH", "MEDIUM", "LOW"]
ExpiryWindowBucket = Literal["expired", "within_7d", "within_15d", "within_30d", "within_60d", "beyond_60d"]
RecommendedActionType = Literal[
    "authorized_disposal",
    "quarantine_review",
    "propose_redistribution",
    "prioritize_fefo_dispensing",
    "monitor_fefo",
]


class BatchExpiryAnalysisResponse(BaseModel):
    """Expiry, FEFO priority, and wastage forecast for an individual medicine batch."""

    batch_id: int
    batch_number: str
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_category: str
    medicine_unit: str
    unit_cost: float

    # Shelf life & status
    manufacture_date: date
    expiry_date: date
    days_until_expiry: int
    expiry_window: ExpiryWindowBucket
    batch_status: str
    is_expired: bool
    is_quarantined: bool
    is_usable: bool

    # Quantities & FEFO
    batch_quantity: int
    usable_quantity: int
    excluded_quantity: int
    fefo_priority: int | None = None
    facility_usable_total: int = 0
    facility_batches_count: int = 0

    # Consumption & wastage forecast
    forecast_daily_demand: float
    avg_7d_consumption: float
    avg_30d_consumption: float
    estimated_consumed_before_expiry: float
    estimated_remaining_at_expiry: float
    potential_wastage: float
    potential_wastage_value: float

    # Risk & recommendations
    risk_category: ExpiryRiskCategory
    recommended_action: RecommendedActionType
    explanation: str
    recommendations: list[str] = Field(default_factory=list)


class FacilityFefoSibling(BaseModel):
    """Sibling batch of the same medicine at the same facility in FEFO context."""

    batch_id: int
    batch_number: str
    expiry_date: date
    days_until_expiry: int
    batch_status: str
    is_usable: bool
    batch_quantity: int
    usable_quantity: int
    fefo_priority: int | None = None
    estimated_consumed_before_expiry: float
    potential_wastage: float
    risk_category: ExpiryRiskCategory


class BatchExpiryDetailResponse(BatchExpiryAnalysisResponse):
    """Detailed batch expiry view including facility FEFO queue."""

    fefo_queue: list[FacilityFefoSibling] = Field(default_factory=list)


class ExpiryWindowMetric(BaseModel):
    """Aggregated counts and units for an expiry window bucket."""

    window_key: ExpiryWindowBucket
    label: str
    batch_count: int
    total_units: int
    usable_units: int
    potential_wastage_units: float
    potential_wastage_value: float


class ExpirySummaryResponse(BaseModel):
    """Aggregate expiry risk, window counts, and wastage summary."""

    as_of_date: date
    total_batches: int
    usable_batches_count: int
    expired_batches_count: int
    quarantined_batches_count: int

    within_7d_count: int
    within_15d_count: int
    within_30d_count: int
    within_60d_count: int

    expired_risk_count: int
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int

    total_usable_units: int
    total_excluded_units: int
    total_estimated_wastage_units: float
    total_estimated_wastage_value: float

    window_breakdown: list[ExpiryWindowMetric] = Field(default_factory=list)
    top_wastage_batches: list[BatchExpiryAnalysisResponse] = Field(default_factory=list)
