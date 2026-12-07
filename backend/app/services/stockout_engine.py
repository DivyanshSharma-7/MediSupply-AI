"""Predictive medicine stockout intelligence engine powered by Pandas and NumPy."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.db.models import (
    ConsumptionHistory,
    IncomingShipment,
    Inventory,
    MedicineBatch,
)
from app.schemas.prediction import (
    ConsumptionPoint,
    DailyProjectionPoint,
    PredictionShipmentInfo,
    PredictionSummaryResponse,
    PredictionThresholdConfig,
    RiskCategory,
    StockoutPredictionDetailResponse,
    StockoutPredictionResponse,
    TrendDirection,
)

RISK_ORDER: dict[RiskCategory, int] = {
    "CRITICAL": 0,
    "HIGH": 1,
    "MEDIUM": 2,
    "SAFE": 3,
}

USABLE_BATCH_STATUSES = {"active", "near_expiry"}
ACTIVE_SHIPMENT_STATUSES = {"ordered", "in_transit", "delayed"}


def _compute_usable_stock(
    inventory: Inventory,
    batches: list[MedicineBatch],
    as_of_date: date,
) -> tuple[int, int]:
    """Return (usable_stock, excluded_unusable_stock) from non-expired valid batches.

    Falls back to inventory.quantity_on_hand when no batch records exist.
    """
    if not batches:
        return max(0, int(inventory.quantity_on_hand)), 0

    usable = 0
    excluded = 0
    for batch in batches:
        qty = max(0, int(batch.quantity))
        is_usable = (
            qty > 0
            and batch.status in USABLE_BATCH_STATUSES
            and batch.expiry_date > as_of_date
        )
        if is_usable:
            usable += qty
        else:
            excluded += qty

    return usable, excluded


def _compute_demand_metrics(
    records: list[ConsumptionHistory],
    as_of_date: date,
    settings: Settings,
) -> dict:
    """Compute 7d, 30d, 90d averages, weighted moving average, and trend using Pandas/NumPy."""
    valid_rows = [
        (r.date, max(0, int(r.quantity_consumed)))
        for r in records
        if r.date <= as_of_date
    ]
    if not valid_rows:
        return {
            "avg_7d": 0.0,
            "avg_30d": 0.0,
            "avg_90d": 0.0,
            "wma": 0.0,
            "forecast_daily_demand": 0.0,
            "trend": "no_history",
            "trend_pct": 0.0,
            "history_days_count": 0,
            "series_90d": [],
        }

    df = pd.DataFrame(valid_rows, columns=["date", "quantity_consumed"])
    daily_series = df.groupby("date")["quantity_consumed"].sum().sort_index()
    earliest_date: date = daily_series.index.min()

    def window_avg(window_days: int) -> float:
        window_start = as_of_date - timedelta(days=window_days - 1)
        effective_start = max(window_start, earliest_date)
        if effective_start > as_of_date:
            return 0.0
        idx = pd.date_range(start=effective_start, end=as_of_date, freq="D").date
        reindexed = daily_series.reindex(idx, fill_value=0.0).to_numpy(dtype=float)
        return float(np.mean(reindexed)) if reindexed.size > 0 else 0.0

    avg_7d = window_avg(7)
    avg_30d = window_avg(30)
    avg_90d = window_avg(90)

    w7 = max(0.0, float(settings.forecast_weight_7d))
    w30 = max(0.0, float(settings.forecast_weight_30d))
    w90 = max(0.0, float(settings.forecast_weight_90d))
    weight_sum = w7 + w30 + w90
    if weight_sum <= 0:
        w7, w30, w90, weight_sum = 0.5, 0.35, 0.15, 1.0

    wma = (w7 * avg_7d + w30 * avg_30d + w90 * avg_90d) / weight_sum
    forecast_daily = round(max(0.0, float(wma)), 2)

    baseline = avg_30d if avg_30d > 0 else avg_90d
    if baseline > 0:
        trend_pct = round(((avg_7d - baseline) / baseline) * 100.0, 1)
    elif avg_7d > 0:
        trend_pct = 100.0
    else:
        trend_pct = 0.0

    if trend_pct >= settings.forecast_trend_threshold_pct:
        trend: TrendDirection = "rising"
    elif trend_pct <= -settings.forecast_trend_threshold_pct:
        trend = "falling"
    else:
        trend = "stable"

    start_90 = max(as_of_date - timedelta(days=89), earliest_date)
    idx_90 = pd.date_range(start=start_90, end=as_of_date, freq="D").date
    filled_90 = daily_series.reindex(idx_90, fill_value=0)
    series_90d = [
        ConsumptionPoint(date=dt, quantity_consumed=int(val))
        for dt, val in filled_90.items()
    ]

    return {
        "avg_7d": round(avg_7d, 2),
        "avg_30d": round(avg_30d, 2),
        "avg_90d": round(avg_90d, 2),
        "wma": round(wma, 2),
        "forecast_daily_demand": forecast_daily,
        "trend": trend,
        "trend_pct": trend_pct,
        "history_days_count": int(len(daily_series)),
        "series_90d": series_90d,
    }


def _simulate_projection(
    usable_stock: int,
    forecast_daily_demand: float,
    shipments: list[IncomingShipment],
    minimum_stock: int,
    safety_stock: int,
    as_of_date: date,
    planning_horizon: int,
) -> dict:
    """Simulate day-by-day stock trajectory respecting exact shipment arrival dates."""
    active_shipments = [
        s for s in shipments if s.status in ACTIVE_SHIPMENT_STATUSES and s.quantity > 0
    ]
    active_shipments.sort(key=lambda s: s.expected_delivery_date)

    arrivals_by_date: dict[date, int] = defaultdict(int)
    for shipment in active_shipments:
        # Never add a shipment before its expected arrival date;
        # overdue shipments (<= as_of_date) are flagged, not silently credited.
        if shipment.expected_delivery_date > as_of_date:
            arrivals_by_date[shipment.expected_delivery_date] += int(shipment.quantity)

    max_sim_days = max(planning_horizon, 365)
    running_stock = float(usable_stock)
    first_stockout_day: int | None = 0 if usable_stock <= 0 else None

    projected_by_day: dict[int, float] = {0: round(running_stock, 2)}
    timeline: list[DailyProjectionPoint] = [
        DailyProjectionPoint(
            day_offset=0,
            date=as_of_date,
            projected_stock=round(running_stock, 2),
            incoming_shipment_qty=0,
            minimum_stock=minimum_stock,
            safety_stock=safety_stock,
        )
    ]

    min_stock_in_horizon = running_stock

    for day_offset in range(1, max_sim_days + 1):
        sim_date = as_of_date + timedelta(days=day_offset)
        arriving_qty = arrivals_by_date.get(sim_date, 0)
        if arriving_qty > 0:
            running_stock += arriving_qty

        if forecast_daily_demand > 0:
            running_stock -= forecast_daily_demand

        if running_stock <= 0.0:
            running_stock = 0.0
            if first_stockout_day is None:
                first_stockout_day = day_offset

        if day_offset <= planning_horizon:
            min_stock_in_horizon = min(min_stock_in_horizon, running_stock)
            timeline.append(
                DailyProjectionPoint(
                    day_offset=day_offset,
                    date=sim_date,
                    projected_stock=round(running_stock, 2),
                    incoming_shipment_qty=arriving_qty,
                    minimum_stock=minimum_stock,
                    safety_stock=safety_stock,
                )
            )

        if day_offset in {7, 15, 30}:
            projected_by_day[day_offset] = round(running_stock, 2)

        # Once past planning horizon and all future shipments, we can project analytically
        if day_offset > planning_horizon and (
            not arrivals_by_date or sim_date > max(arrivals_by_date.keys())
        ):
            if first_stockout_day is None and forecast_daily_demand > 0 and running_stock > 0:
                extra_days = int(np.ceil(running_stock / forecast_daily_demand))
                first_stockout_day = day_offset + extra_days
            break

    projected_stockout_date = (
        as_of_date + timedelta(days=first_stockout_day)
        if first_stockout_day is not None
        else None
    )

    if usable_stock <= 0:
        days_remaining: float | None = 0.0
    elif forecast_daily_demand <= 0:
        days_remaining = None
    else:
        days_remaining = round(usable_stock / forecast_daily_demand, 1)

    shipment_infos = [
        PredictionShipmentInfo(
            id=s.id,
            purchase_order_number=s.purchase_order_number,
            supplier_name=s.supplier_name,
            quantity=s.quantity,
            expected_delivery_date=s.expected_delivery_date,
            days_until_arrival=(s.expected_delivery_date - as_of_date).days,
            status=s.status,
            is_overdue=s.expected_delivery_date <= as_of_date,
            arrives_before_stockout=(
                None
                if projected_stockout_date is None
                else s.expected_delivery_date < projected_stockout_date
            ),
        )
        for s in active_shipments
    ]

    return {
        "days_of_stock_remaining": days_remaining,
        "projected_days_until_stockout": first_stockout_day,
        "projected_stock_7d": projected_by_day.get(7, round(running_stock, 2)),
        "projected_stock_15d": projected_by_day.get(15, round(running_stock, 2)),
        "projected_stock_30d": projected_by_day.get(30, round(running_stock, 2)),
        "projected_stockout_date": projected_stockout_date,
        "min_stock_in_horizon": round(min_stock_in_horizon, 2),
        "shipment_infos": shipment_infos,
        "total_incoming_quantity": sum(s.quantity for s in active_shipments),
        "timeline": timeline,
    }


def _classify_risk(
    usable_stock: int,
    safety_stock: int,
    minimum_stock: int,
    projected_days_until_stockout: int | None,
    min_stock_in_horizon: float,
    settings: Settings,
) -> RiskCategory:
    """Classify inventory risk using configurable thresholds."""
    horizon = settings.forecast_planning_horizon_days

    if usable_stock <= safety_stock or (
        projected_days_until_stockout is not None
        and projected_days_until_stockout <= horizon
    ):
        return "CRITICAL"

    if usable_stock <= minimum_stock or min_stock_in_horizon < minimum_stock:
        return "HIGH"

    approach_limit = minimum_stock * settings.risk_medium_min_stock_buffer_ratio
    if min_stock_in_horizon <= approach_limit or (
        projected_days_until_stockout is not None
        and projected_days_until_stockout <= settings.risk_medium_stockout_window_days
    ):
        return "MEDIUM"

    return "SAFE"


def _build_explanation(
    facility_code: str,
    medicine_name: str,
    unit: str,
    usable_stock: int,
    excluded_unusable: int,
    safety_stock: int,
    minimum_stock: int,
    demand: dict,
    projection: dict,
    risk_category: RiskCategory,
    planning_horizon: int,
) -> str:
    """Generate a concise, grounded natural-language explanation for the prediction."""
    parts: list[str] = []

    if usable_stock <= 0:
        parts.append(
            f"{facility_code} has 0 usable {unit} of {medicine_name} (safety stock: {safety_stock})."
        )
    elif usable_stock <= safety_stock:
        parts.append(
            f"Usable stock ({usable_stock} {unit}) is below safety stock ({safety_stock} {unit})."
        )
    elif usable_stock <= minimum_stock:
        parts.append(
            f"Usable stock ({usable_stock} {unit}) is below minimum threshold ({minimum_stock} {unit})."
        )
    else:
        parts.append(
            f"Current usable stock is {usable_stock} {unit} (safety: {safety_stock}, min: {minimum_stock})."
        )

    if excluded_unusable > 0:
        parts.append(
            f"Excluded {excluded_unusable} expired/non-usable {unit} from available stock."
        )

    forecast_daily = demand["forecast_daily_demand"]
    if demand["history_days_count"] == 0:
        parts.append("No historical consumption records found; forecast daily demand is 0.0.")
    elif forecast_daily == 0:
        parts.append("Recent consumption is 0.0/day; no active depletion projected.")
    else:
        parts.append(
            f"Forecast demand is {forecast_daily} {unit}/day "
            f"(7d avg {demand['avg_7d']}, 30d avg {demand['avg_30d']}, trend: {demand['trend']})."
        )

    stockout_date = projection["projected_stockout_date"]
    stockout_days = projection["projected_days_until_stockout"]
    if stockout_date is not None and stockout_days is not None:
        if stockout_days == 0:
            parts.append("Item is currently out of usable stock.")
        else:
            parts.append(
                f"Projected stockout in {stockout_days} days ({stockout_date.isoformat()})."
            )
    else:
        parts.append(
            f"Stock remains sufficient beyond the {planning_horizon}-day planning horizon "
            f"(30d projected: {projection['projected_stock_30d']} {unit})."
        )

    shipments: list[PredictionShipmentInfo] = projection["shipment_infos"]
    if shipments:
        nxt = shipments[0]
        if nxt.is_overdue:
            parts.append(
                f"Overdue shipment {nxt.purchase_order_number} (+{nxt.quantity} {unit}, "
                f"expected {nxt.expected_delivery_date.isoformat()}) not yet delivered."
            )
        elif stockout_date is not None and nxt.expected_delivery_date >= stockout_date:
            parts.append(
                f"Next shipment {nxt.purchase_order_number} (+{nxt.quantity} {unit} on "
                f"{nxt.expected_delivery_date.isoformat()}) arrives AFTER projected stockout."
            )
        else:
            parts.append(
                f"Incoming shipment {nxt.purchase_order_number} (+{nxt.quantity} {unit}) "
                f"scheduled in {nxt.days_until_arrival} days ({nxt.expected_delivery_date.isoformat()})."
            )
    elif risk_category in {"CRITICAL", "HIGH"}:
        parts.append("No active incoming shipments scheduled.")

    return " ".join(parts)


def evaluate_inventory_prediction(
    inventory: Inventory,
    batches: list[MedicineBatch],
    consumption_records: list[ConsumptionHistory],
    shipments: list[IncomingShipment],
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> StockoutPredictionDetailResponse:
    """Run full stockout prediction for a single Inventory record."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()
    planning_horizon = cfg.forecast_planning_horizon_days

    usable_stock, excluded_unusable = _compute_usable_stock(inventory, batches, ref_date)
    demand = _compute_demand_metrics(consumption_records, ref_date, cfg)
    projection = _simulate_projection(
        usable_stock=usable_stock,
        forecast_daily_demand=demand["forecast_daily_demand"],
        shipments=shipments,
        minimum_stock=inventory.minimum_stock,
        safety_stock=inventory.safety_stock,
        as_of_date=ref_date,
        planning_horizon=planning_horizon,
    )

    risk_category = _classify_risk(
        usable_stock=usable_stock,
        safety_stock=inventory.safety_stock,
        minimum_stock=inventory.minimum_stock,
        projected_days_until_stockout=projection["projected_days_until_stockout"],
        min_stock_in_horizon=projection["min_stock_in_horizon"],
        settings=cfg,
    )

    explanation = _build_explanation(
        facility_code=inventory.facility.code,
        medicine_name=inventory.medicine.name,
        unit=inventory.medicine.unit,
        usable_stock=usable_stock,
        excluded_unusable=excluded_unusable,
        safety_stock=inventory.safety_stock,
        minimum_stock=inventory.minimum_stock,
        demand=demand,
        projection=projection,
        risk_category=risk_category,
        planning_horizon=planning_horizon,
    )

    shipment_infos = projection["shipment_infos"]
    return StockoutPredictionDetailResponse(
        inventory_id=inventory.id,
        facility_id=inventory.facility_id,
        facility_code=inventory.facility.code,
        facility_name=inventory.facility.name,
        medicine_id=inventory.medicine_id,
        medicine_sku=inventory.medicine.sku,
        medicine_name=inventory.medicine.name,
        medicine_category=inventory.medicine.category,
        medicine_unit=inventory.medicine.unit,
        is_critical_medicine=inventory.medicine.is_critical,
        current_stock=usable_stock,
        recorded_stock=inventory.quantity_on_hand,
        excluded_unusable_stock=excluded_unusable,
        safety_stock=inventory.safety_stock,
        minimum_stock=inventory.minimum_stock,
        reorder_point=inventory.reorder_point,
        max_capacity=inventory.max_capacity,
        avg_7d_consumption=demand["avg_7d"],
        avg_30d_consumption=demand["avg_30d"],
        avg_90d_consumption=demand["avg_90d"],
        weighted_moving_average=demand["wma"],
        forecast_daily_demand=demand["forecast_daily_demand"],
        demand_trend=demand["trend"],
        demand_trend_pct=demand["trend_pct"],
        history_days_count=demand["history_days_count"],
        days_of_stock_remaining=projection["days_of_stock_remaining"],
        projected_days_until_stockout=projection["projected_days_until_stockout"],
        projected_stock_7d=projection["projected_stock_7d"],
        projected_stock_15d=projection["projected_stock_15d"],
        projected_stock_30d=projection["projected_stock_30d"],
        projected_stockout_date=projection["projected_stockout_date"],
        total_incoming_quantity=projection["total_incoming_quantity"],
        next_shipment=shipment_infos[0] if shipment_infos else None,
        incoming_shipments=shipment_infos,
        risk_category=risk_category,
        explanation=explanation,
        projection_timeline=projection["timeline"],
        consumption_history_90d=demand["series_90d"],
    )


def _load_grouped_data(
    db: Session,
    as_of_date: date,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    inventory_id: int | None = None,
) -> tuple[
    list[Inventory],
    dict[tuple[int, int], list[MedicineBatch]],
    dict[tuple[int, int], list[ConsumptionHistory]],
    dict[tuple[int, int], list[IncomingShipment]],
]:
    """Batch-load inventories and related batches, consumption, and shipments."""
    inv_stmt = (
        select(Inventory)
        .options(joinedload(Inventory.facility), joinedload(Inventory.medicine))
    )
    if inventory_id is not None:
        inv_stmt = inv_stmt.where(Inventory.id == inventory_id)
    if facility_id is not None:
        inv_stmt = inv_stmt.where(Inventory.facility_id == facility_id)
    if medicine_id is not None:
        inv_stmt = inv_stmt.where(Inventory.medicine_id == medicine_id)

    inventories = list(db.scalars(inv_stmt).all())
    if not inventories:
        return [], {}, {}, {}

    fac_ids = {inv.facility_id for inv in inventories}
    med_ids = {inv.medicine_id for inv in inventories}

    batches_by_key: dict[tuple[int, int], list[MedicineBatch]] = defaultdict(list)
    for b in db.scalars(
        select(MedicineBatch).where(
            MedicineBatch.facility_id.in_(fac_ids),
            MedicineBatch.medicine_id.in_(med_ids),
        )
    ).all():
        batches_by_key[(b.facility_id, b.medicine_id)].append(b)

    cutoff_90d = as_of_date - timedelta(days=90)
    consumption_by_key: dict[tuple[int, int], list[ConsumptionHistory]] = defaultdict(list)
    for c in db.scalars(
        select(ConsumptionHistory).where(
            ConsumptionHistory.facility_id.in_(fac_ids),
            ConsumptionHistory.medicine_id.in_(med_ids),
            ConsumptionHistory.date >= cutoff_90d,
            ConsumptionHistory.date <= as_of_date,
        )
    ).all():
        consumption_by_key[(c.facility_id, c.medicine_id)].append(c)

    shipments_by_key: dict[tuple[int, int], list[IncomingShipment]] = defaultdict(list)
    for s in db.scalars(
        select(IncomingShipment).where(
            IncomingShipment.facility_id.in_(fac_ids),
            IncomingShipment.medicine_id.in_(med_ids),
            IncomingShipment.status.in_(ACTIVE_SHIPMENT_STATUSES),
        )
    ).all():
        shipments_by_key[(s.facility_id, s.medicine_id)].append(s)

    return inventories, batches_by_key, consumption_by_key, shipments_by_key


def generate_predictions(
    db: Session,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    risk_category: str | None = None,
    search: str | None = None,
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> list[StockoutPredictionResponse]:
    """Generate sorted stockout predictions for matching inventory records."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()

    inventories, batches_map, consumption_map, shipments_map = _load_grouped_data(
        db=db, as_of_date=ref_date, facility_id=facility_id, medicine_id=medicine_id
    )

    normalized_risk = risk_category.upper().strip() if risk_category else None
    search_lower = search.strip().lower() if search else None

    predictions: list[StockoutPredictionResponse] = []
    for inv in inventories:
        if search_lower:
            haystack = (
                f"{inv.facility.code} {inv.facility.name} "
                f"{inv.medicine.sku} {inv.medicine.name} {inv.medicine.category}"
            ).lower()
            if search_lower not in haystack:
                continue

        key = (inv.facility_id, inv.medicine_id)
        detail = evaluate_inventory_prediction(
            inventory=inv,
            batches=batches_map.get(key, []),
            consumption_records=consumption_map.get(key, []),
            shipments=shipments_map.get(key, []),
            as_of_date=ref_date,
            settings=cfg,
        )
        if normalized_risk and detail.risk_category != normalized_risk:
            continue

        # Strip detail-only arrays for lightweight list payload
        predictions.append(
            StockoutPredictionResponse(
                **detail.model_dump(exclude={"projection_timeline", "consumption_history_90d"})
            )
        )

    predictions.sort(
        key=lambda p: (
            RISK_ORDER[p.risk_category],
            p.projected_days_until_stockout if p.projected_days_until_stockout is not None else 9999,
            p.days_of_stock_remaining if p.days_of_stock_remaining is not None else 9999.0,
            p.facility_code,
            p.medicine_sku,
        )
    )
    return predictions


def generate_prediction_detail(
    db: Session,
    inventory_id: int,
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> StockoutPredictionDetailResponse | None:
    """Generate full detailed prediction for a single inventory record."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()
    inventories, batches_map, consumption_map, shipments_map = _load_grouped_data(
        db=db, as_of_date=ref_date, inventory_id=inventory_id
    )
    if not inventories:
        return None
    inv = inventories[0]
    key = (inv.facility_id, inv.medicine_id)
    return evaluate_inventory_prediction(
        inventory=inv,
        batches=batches_map.get(key, []),
        consumption_records=consumption_map.get(key, []),
        shipments=shipments_map.get(key, []),
        as_of_date=ref_date,
        settings=cfg,
    )


def generate_prediction_summary(
    db: Session,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> PredictionSummaryResponse:
    """Aggregate stockout risk counts and top urgent alerts."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()

    predictions = generate_predictions(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
        as_of_date=ref_date,
        settings=cfg,
    )

    critical_count = sum(1 for p in predictions if p.risk_category == "CRITICAL")
    high_count = sum(1 for p in predictions if p.risk_category == "HIGH")
    medium_count = sum(1 for p in predictions if p.risk_category == "MEDIUM")
    safe_count = sum(1 for p in predictions if p.risk_category == "SAFE")

    stockout_7d = sum(
        1
        for p in predictions
        if p.projected_days_until_stockout is not None and p.projected_days_until_stockout <= 7
    )
    stockout_30d = sum(
        1
        for p in predictions
        if p.projected_days_until_stockout is not None and p.projected_days_until_stockout <= 30
    )

    return PredictionSummaryResponse(
        as_of_date=ref_date,
        total_evaluated=len(predictions),
        critical_count=critical_count,
        high_count=high_count,
        medium_count=medium_count,
        safe_count=safe_count,
        stockout_within_7d_count=stockout_7d,
        stockout_within_30d_count=stockout_30d,
        total_usable_units=sum(p.current_stock for p in predictions),
        total_excluded_unusable_units=sum(p.excluded_unusable_stock for p in predictions),
        thresholds=PredictionThresholdConfig(
            planning_horizon_days=cfg.forecast_planning_horizon_days,
            weight_7d=cfg.forecast_weight_7d,
            weight_30d=cfg.forecast_weight_30d,
            weight_90d=cfg.forecast_weight_90d,
            trend_threshold_pct=cfg.forecast_trend_threshold_pct,
            medium_min_stock_buffer_ratio=cfg.risk_medium_min_stock_buffer_ratio,
            medium_stockout_window_days=cfg.risk_medium_stockout_window_days,
        ),
        top_risks=[p for p in predictions if p.risk_category in {"CRITICAL", "HIGH"}][:5],
    )
