"""Intelligent Procurement Suggestions engine (simulated lead times and pricing)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
import math
from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.db.models import Medicine, ProcurementSuggestion, TransferProposal
from app.schemas.prediction import StockoutPredictionResponse
from app.schemas.procurement import (
    GenerateProcurementResponse,
    ProcurementPriority,
    ProcurementSuggestionResponse,
    ProcurementSummaryResponse,
)
from app.services.stockout_engine import generate_predictions

PRIORITY_ORDER: dict[str, int] = {
    "URGENT": 0,
    "HIGH": 1,
    "MEDIUM": 2,
    "LOW": 3,
}


def _classify_priority(
    pred: StockoutPredictionResponse,
    effective_supply: int,
    recommended_qty: int,
    target_stock_level: int,
    lead_time_days: int,
) -> tuple[ProcurementPriority, float]:
    """Determine procurement priority and deterministic ranking score."""
    if pred.risk_category == "CRITICAL" and (
        pred.current_stock <= pred.safety_stock
        or (pred.days_of_stock_remaining is not None and pred.days_of_stock_remaining <= lead_time_days)
    ):
        priority: ProcurementPriority = "URGENT"
        base_score = 80.0
    elif pred.risk_category in {"CRITICAL", "HIGH"}:
        priority = "HIGH"
        base_score = 65.0 if pred.risk_category == "CRITICAL" else 52.0
    elif pred.risk_category == "MEDIUM" or effective_supply <= pred.reorder_point:
        priority = "MEDIUM"
        base_score = 35.0
    else:
        priority = "LOW"
        base_score = 15.0

    shortfall_ratio = min(1.0, recommended_qty / max(1, target_stock_level))
    critical_bonus = 8.0 if pred.is_critical_medicine else 0.0
    score = round(min(100.0, base_score + (12.0 * shortfall_ratio) + critical_bonus), 1)
    return priority, score


def _serialize_suggestion(item: ProcurementSuggestion) -> ProcurementSuggestionResponse:
    return ProcurementSuggestionResponse(
        id=item.id,
        facility_id=item.facility_id,
        facility_code=item.facility.code,
        facility_name=item.facility.name,
        medicine_id=item.medicine_id,
        medicine_sku=item.medicine.sku,
        medicine_name=item.medicine.name,
        medicine_category=item.medicine.category,
        medicine_unit=item.medicine.unit,
        is_critical_medicine=item.medicine.is_critical,
        current_stock=item.current_stock,
        safety_stock=item.safety_stock,
        minimum_stock=item.minimum_stock,
        reorder_point=item.reorder_point,
        max_capacity=item.max_capacity,
        forecast_daily_demand=item.forecast_daily_demand,
        days_of_stock_remaining=item.days_of_stock_remaining,
        stockout_risk=item.stockout_risk,
        incoming_shipments_qty=item.incoming_shipments_qty,
        active_transfers_in_qty=item.active_transfers_in_qty,
        lead_time_days=item.lead_time_days,
        target_coverage_days=item.target_coverage_days,
        target_stock_level=item.target_stock_level,
        recommended_quantity=item.recommended_quantity,
        approved_quantity=item.approved_quantity,
        estimated_unit_cost=item.estimated_unit_cost,
        estimated_total_cost=item.estimated_total_cost,
        is_simulated_pricing=True,
        is_simulated_lead_time=True,
        expected_stock_before_procurement=item.expected_stock_before_procurement,
        expected_stock_after_procurement=item.expected_stock_after_procurement,
        priority=item.priority,  # type: ignore[arg-type]
        priority_score=item.priority_score,
        status=item.status,  # type: ignore[arg-type]
        explanation=item.explanation,
        decision_notes=item.decision_notes,
        approved_at=item.approved_at,
        rejected_at=item.rejected_at,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def generate_procurement_suggestions(
    db: Session,
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> GenerateProcurementResponse:
    """Evaluate stock, demand, shipments, and active transfers to generate procurement suggestions."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()
    lead_time = max(1, int(cfg.procurement_default_lead_time_days))
    coverage_days = max(1, int(cfg.procurement_target_coverage_days))

    predictions = generate_predictions(db=db, as_of_date=ref_date, settings=cfg)
    med_map = {m.id: m for m in db.scalars(select(Medicine)).all()}

    # Load active incoming & committed outgoing redistribution proposals
    included_statuses = (
        {"pending", "approved"} if cfg.procurement_include_pending_transfers else {"approved"}
    )
    transfers = db.scalars(
        select(TransferProposal).where(
            func.lower(TransferProposal.status).in_(["pending", "approved"])
        )
    ).all()

    transfers_in_map: dict[tuple[int, int], int] = defaultdict(int)
    transfers_out_approved_map: dict[tuple[int, int], int] = defaultdict(int)
    for t in transfers:
        t_status = t.status.lower()
        t_qty = t.approved_quantity or t.proposed_quantity
        if t_status in included_statuses:
            transfers_in_map[(t.target_facility_id, t.medicine_id)] += t_qty
        if t_status == "approved":
            transfers_out_approved_map[(t.source_facility_id, t.medicine_id)] += t_qty

    # Refresh PENDING suggestions without touching APPROVED or REJECTED records
    db.execute(delete(ProcurementSuggestion).where(ProcurementSuggestion.status == "PENDING"))
    db.flush()

    existing_approved_keys = {
        (row.facility_id, row.medicine_id)
        for row in db.scalars(
            select(ProcurementSuggestion).where(ProcurementSuggestion.status == "APPROVED")
        ).all()
    }

    created_count = 0
    for pred in predictions:
        key = (pred.facility_id, pred.medicine_id)
        if key in existing_approved_keys:
            continue

        incoming_qty = pred.total_incoming_quantity
        transfers_in_qty = transfers_in_map.get(key, 0)
        transfers_out_qty = transfers_out_approved_map.get(key, 0)
        effective_supply = max(
            0, pred.current_stock + incoming_qty + transfers_in_qty - transfers_out_qty
        )

        total_horizon_days = lead_time + coverage_days
        horizon_demand = math.ceil(pred.forecast_daily_demand * total_horizon_days)
        target_stock_level = max(pred.minimum_stock, pred.safety_stock + horizon_demand)

        qualifies = (
            pred.risk_category in {"CRITICAL", "HIGH", "MEDIUM"}
            or effective_supply <= pred.reorder_point
        )
        if not qualifies or effective_supply >= target_stock_level:
            continue

        raw_shortfall = target_stock_level - effective_supply
        lead_time_demand = math.ceil(pred.forecast_daily_demand * lead_time)
        projected_at_delivery = max(0, effective_supply - lead_time_demand)
        capacity_headroom = max(0, pred.max_capacity - projected_at_delivery)
        recommended_qty = min(raw_shortfall, capacity_headroom)
        if recommended_qty <= 0:
            continue

        med = med_map.get(pred.medicine_id)
        unit_cost = round(float(med.unit_cost) if med else 0.0, 2)
        total_cost = round(recommended_qty * unit_cost, 2)

        priority, priority_score = _classify_priority(
            pred=pred,
            effective_supply=effective_supply,
            recommended_qty=recommended_qty,
            target_stock_level=target_stock_level,
            lead_time_days=lead_time,
        )

        expected_after = effective_supply + recommended_qty
        explanation = (
            f"{pred.facility_code} has {pred.current_stock} usable {pred.medicine_unit} of "
            f"{pred.medicine_name} (risk: {pred.risk_category}, safety: {pred.safety_stock}, "
            f"min: {pred.minimum_stock}, forecast demand: {pred.forecast_daily_demand}/day). "
            f"Accounting for +{incoming_qty} incoming shipment(s), +{transfers_in_qty} active "
            f"inbound redistribution, and -{transfers_out_qty} approved outbound transfer gives "
            f"effective supply of {effective_supply} {pred.medicine_unit}. "
            f"Target requirement for {lead_time}d simulated lead time + {coverage_days}d coverage "
            f"plus safety stock is {target_stock_level} {pred.medicine_unit}, yielding a recommended "
            f"order of {recommended_qty} {pred.medicine_unit} (expected stock after procurement: "
            f"{expected_after} {pred.medicine_unit}). Estimated cost ${total_cost:,.2f} uses "
            f"simulated catalog pricing (${unit_cost:.2f}/{pred.medicine_unit}); no live PO placed."
        )

        suggestion = ProcurementSuggestion(
            facility_id=pred.facility_id,
            medicine_id=pred.medicine_id,
            current_stock=pred.current_stock,
            safety_stock=pred.safety_stock,
            minimum_stock=pred.minimum_stock,
            reorder_point=pred.reorder_point,
            max_capacity=pred.max_capacity,
            forecast_daily_demand=pred.forecast_daily_demand,
            days_of_stock_remaining=pred.days_of_stock_remaining,
            stockout_risk=pred.risk_category,
            incoming_shipments_qty=incoming_qty,
            active_transfers_in_qty=transfers_in_qty,
            lead_time_days=lead_time,
            target_coverage_days=coverage_days,
            target_stock_level=target_stock_level,
            recommended_quantity=recommended_qty,
            approved_quantity=None,
            estimated_unit_cost=unit_cost,
            estimated_total_cost=total_cost,
            expected_stock_before_procurement=effective_supply,
            expected_stock_after_procurement=expected_after,
            priority=priority,
            priority_score=priority_score,
            status="PENDING",
            explanation=explanation,
        )
        db.add(suggestion)
        existing_approved_keys.add(key)
        created_count += 1

    db.commit()

    suggestions = list_procurement_suggestions(db=db)
    return GenerateProcurementResponse(
        generated_count=created_count,
        existing_approved_kept=sum(1 for s in suggestions if s.status == "APPROVED"),
        simulated_assumptions={
            "is_simulated_pricing": True,
            "is_simulated_lead_time": True,
            "default_lead_time_days": lead_time,
            "target_coverage_days": coverage_days,
            "include_pending_transfers": cfg.procurement_include_pending_transfers,
        },
        suggestions=suggestions,
    )


def list_procurement_suggestions(
    db: Session,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    suggestion_status: str | None = None,
    priority: str | None = None,
    risk: str | None = None,
    search: str | None = None,
) -> list[ProcurementSuggestionResponse]:
    """List procurement suggestions with optional filters."""
    stmt = (
        select(ProcurementSuggestion)
        .options(
            joinedload(ProcurementSuggestion.facility),
            joinedload(ProcurementSuggestion.medicine),
        )
        .order_by(
            ProcurementSuggestion.priority_score.desc(),
            ProcurementSuggestion.estimated_total_cost.desc(),
        )
    )
    if facility_id is not None:
        stmt = stmt.where(ProcurementSuggestion.facility_id == facility_id)
    if medicine_id is not None:
        stmt = stmt.where(ProcurementSuggestion.medicine_id == medicine_id)
    if suggestion_status:
        stmt = stmt.where(ProcurementSuggestion.status == suggestion_status.upper().strip())
    if priority:
        stmt = stmt.where(ProcurementSuggestion.priority == priority.upper().strip())
    if risk:
        stmt = stmt.where(ProcurementSuggestion.stockout_risk == risk.upper().strip())

    rows = db.scalars(stmt).all()
    search_lower = search.strip().lower() if search else None

    results: list[ProcurementSuggestionResponse] = []
    for row in rows:
        if search_lower:
            haystack = (
                f"{row.facility.code} {row.facility.name} "
                f"{row.medicine.sku} {row.medicine.name} {row.medicine.category}"
            ).lower()
            if search_lower not in haystack:
                continue
        results.append(_serialize_suggestion(row))

    results.sort(
        key=lambda r: (
            PRIORITY_ORDER.get(r.priority, 9),
            -r.priority_score,
            r.facility_code,
            r.medicine_sku,
        )
    )
    return results


def get_procurement_suggestion(db: Session, suggestion_id: int) -> ProcurementSuggestionResponse:
    """Get a single procurement suggestion by ID."""
    row = db.scalar(
        select(ProcurementSuggestion)
        .where(ProcurementSuggestion.id == suggestion_id)
        .options(
            joinedload(ProcurementSuggestion.facility),
            joinedload(ProcurementSuggestion.medicine),
        )
    )
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Procurement suggestion not found",
        )
    return _serialize_suggestion(row)


def get_procurement_summary(
    db: Session,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    settings: Settings | None = None,
) -> ProcurementSummaryResponse:
    """Aggregate KPI counts and simulated cost totals for procurement suggestions."""
    cfg = settings or get_settings()
    items = list_procurement_suggestions(
        db=db, facility_id=facility_id, medicine_id=medicine_id
    )
    active_items = [i for i in items if i.status in {"PENDING", "APPROVED"}]

    return ProcurementSummaryResponse(
        total_suggestions=len(items),
        pending_count=sum(1 for i in items if i.status == "PENDING"),
        approved_count=sum(1 for i in items if i.status == "APPROVED"),
        rejected_count=sum(1 for i in items if i.status == "REJECTED"),
        urgent_count=sum(1 for i in active_items if i.priority == "URGENT"),
        high_count=sum(1 for i in active_items if i.priority == "HIGH"),
        medium_count=sum(1 for i in active_items if i.priority == "MEDIUM"),
        low_count=sum(1 for i in active_items if i.priority == "LOW"),
        total_recommended_units=sum(
            i.approved_quantity or i.recommended_quantity for i in active_items
        ),
        total_estimated_cost=round(sum(i.estimated_total_cost for i in active_items), 2),
        approved_estimated_cost=round(
            sum(i.estimated_total_cost for i in items if i.status == "APPROVED"), 2
        ),
        simulated_assumptions={
            "is_simulated_pricing": True,
            "is_simulated_lead_time": True,
            "default_lead_time_days": cfg.procurement_default_lead_time_days,
            "target_coverage_days": cfg.procurement_target_coverage_days,
            "include_pending_transfers": cfg.procurement_include_pending_transfers,
        },
    )


def approve_procurement_suggestion(
    db: Session,
    suggestion_id: int,
    approved_quantity: int | None = None,
    decision_notes: str | None = None,
) -> ProcurementSuggestionResponse:
    """Approve a PENDING procurement suggestion without placing real POs or mutating inventory."""
    row = db.get(ProcurementSuggestion, suggestion_id)
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Procurement suggestion not found",
        )
    if row.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only PENDING suggestions can be approved (current status: {row.status})",
        )

    effective_qty = approved_quantity if approved_quantity is not None else row.recommended_quantity
    if effective_qty <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Approved quantity must be greater than 0",
        )

    lead_time_demand = math.ceil(row.forecast_daily_demand * row.lead_time_days)
    projected_at_delivery = max(0, row.expected_stock_before_procurement - lead_time_demand)
    max_orderable = max(0, row.max_capacity - projected_at_delivery)
    if effective_qty > max_orderable:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Approved quantity ({effective_qty}) exceeds facility projected capacity "
                f"headroom at delivery ({max_orderable})"
            ),
        )

    now = datetime.now(timezone.utc)
    row.approved_quantity = effective_qty
    row.estimated_total_cost = round(effective_qty * row.estimated_unit_cost, 2)
    row.expected_stock_after_procurement = row.expected_stock_before_procurement + effective_qty
    row.status = "APPROVED"
    row.approved_at = now
    row.updated_at = now
    if decision_notes:
        row.decision_notes = decision_notes

    if effective_qty != row.recommended_quantity:
        row.explanation = (
            f"Approved quantity adjusted to {effective_qty} (originally recommended "
            f"{row.recommended_quantity}). Updated simulated cost: "
            f"${row.estimated_total_cost:,.2f}; expected stock after procurement: "
            f"{row.expected_stock_after_procurement}. Simulated estimate only; no live PO placed."
        )

    db.commit()
    return get_procurement_suggestion(db, suggestion_id)


def reject_procurement_suggestion(
    db: Session,
    suggestion_id: int,
    decision_notes: str | None = None,
) -> ProcurementSuggestionResponse:
    """Reject a PENDING or APPROVED procurement suggestion."""
    row = db.get(ProcurementSuggestion, suggestion_id)
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Procurement suggestion not found",
        )
    if row.status not in {"PENDING", "APPROVED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot reject suggestion in {row.status} status",
        )

    now = datetime.now(timezone.utc)
    row.status = "REJECTED"
    row.rejected_at = now
    row.updated_at = now
    if decision_notes:
        row.decision_notes = decision_notes

    db.commit()
    return get_procurement_suggestion(db, suggestion_id)
