"""Pydantic schemas for predictive medicine stockout intelligence."""

from datetime import date
from typing import Literal
from pydantic import BaseModel, Field

RiskCategory = Literal["CRITICAL", "HIGH", "MEDIUM", "SAFE"]
TrendDirection = Literal["rising", "falling", "stable", "no_history"]


class PredictionShipmentInfo(BaseModel):
    """Incoming shipment context included in a stockout prediction."""

    id: int
    purchase_order_number: str
    supplier_name: str
    quantity: int
    expected_delivery_date: date
    days_until_arrival: int
    status: str
    is_overdue: bool = False
    arrives_before_stockout: bool | None = None


class DailyProjectionPoint(BaseModel):
    """Single day point in the inventory projection timeline."""

    day_offset: int
    date: date
    projected_stock: float
    incoming_shipment_qty: int = 0
    minimum_stock: int
    safety_stock: int


class ConsumptionPoint(BaseModel):
    """Single day point in historical consumption."""

    date: date
    quantity_consumed: int


class StockoutPredictionResponse(BaseModel):
    """Core stockout prediction payload for a facility-medicine inventory item."""

    inventory_id: int
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_category: str
    medicine_unit: str
    is_critical_medicine: bool

    # Stock posture
    current_stock: int
    recorded_stock: int
    excluded_unusable_stock: int
    safety_stock: int
    minimum_stock: int
    reorder_point: int
    max_capacity: int

    # Demand forecast metrics
    avg_7d_consumption: float
    avg_30d_consumption: float
    avg_90d_consumption: float
    weighted_moving_average: float
    forecast_daily_demand: float
    demand_trend: TrendDirection
    demand_trend_pct: float
    history_days_count: int

    # Inventory projections
    days_of_stock_remaining: float | None = None
    projected_days_until_stockout: int | None = None
    projected_stock_7d: float
    projected_stock_15d: float
    projected_stock_30d: float
    projected_stockout_date: date | None = None

    # Shipment context
    total_incoming_quantity: int = 0
    next_shipment: PredictionShipmentInfo | None = None
    incoming_shipments: list[PredictionShipmentInfo] = []

    # Risk & explanation
    risk_category: RiskCategory
    explanation: str


class StockoutPredictionDetailResponse(StockoutPredictionResponse):
    """Detailed prediction response including projection & consumption time series."""

    projection_timeline: list[DailyProjectionPoint] = []
    consumption_history_90d: list[ConsumptionPoint] = []


class PredictionThresholdConfig(BaseModel):
    """Active configurable parameters used for forecasting and risk classification."""

    planning_horizon_days: int
    weight_7d: float
    weight_30d: float
    weight_90d: float
    trend_threshold_pct: float
    medium_min_stock_buffer_ratio: float
    medium_stockout_window_days: int


class PredictionSummaryResponse(BaseModel):
    """Aggregate stockout risk summary across evaluated inventory records."""

    as_of_date: date
    total_evaluated: int
    critical_count: int
    high_count: int
    medium_count: int
    safe_count: int
    stockout_within_7d_count: int
    stockout_within_30d_count: int
    total_usable_units: int
    total_excluded_unusable_units: int
    thresholds: PredictionThresholdConfig
    top_risks: list[StockoutPredictionResponse] = Field(default_factory=list)
