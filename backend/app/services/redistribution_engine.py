"""Smart Medicine Redistribution engine with simulated logistics and safe transactions."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import json
import math
from fastapi import HTTPException, status
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.db.models import (
    HealthcareFacility,
    IncomingShipment,
    Inventory,
    Medicine,
    MedicineBatch,
    TransferHistory,
    TransferProposal,
)
from app.schemas.expiry import BatchExpiryAnalysisResponse
from app.schemas.prediction import StockoutPredictionResponse
from app.schemas.redistribution import (
    BatchAllocationItem,
    GenerateRedistributionResponse,
    LogisticsEstimate,
    RedistributionSummaryResponse,
    TransferHistoryResponse,
    TransferProposalResponse,
    UnmetShortageNotice,
)
from app.services.expiry_engine import generate_expiry_analysis
from app.services.stockout_engine import (
    ACTIVE_SHIPMENT_STATUSES,
    RISK_ORDER,
    USABLE_BATCH_STATUSES,
    generate_predictions,
)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in kilometers."""
    radius_km = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2) ** 2
    )
    return 2 * radius_km * math.asin(math.sqrt(a))


def estimate_simulated_logistics(
    source: HealthcareFacility,
    target: HealthcareFacility,
    settings: Settings,
) -> LogisticsEstimate:
    """Compute simulated road distance, transit hours, and shelf-life requirement."""
    if (
        source.latitude is not None
        and source.longitude is not None
        and target.latitude is not None
        and target.longitude is not None
    ):
        straight_km = _haversine_km(
            source.latitude, source.longitude, target.latitude, target.longitude
        )
        # Simulated 1.25x road detour factor
        distance_km = round(max(2.0, straight_km * 1.25), 1)
    else:
        distance_km = 35.0

    speed = max(10.0, float(settings.redistribution_avg_speed_kmh))
    buffer_hours = max(0.0, float(settings.redistribution_handling_buffer_hours))
    transport_hours = round((distance_km / speed) + buffer_hours, 2)
    transport_days = max(1, math.ceil(transport_hours / 24.0))
    required_shelf_life = max(
        settings.redistribution_min_remaining_shelf_life_days,
        transport_days + settings.redistribution_transport_safety_buffer_days,
    )

    return LogisticsEstimate(
        is_simulated=True,
        distance_km=distance_km,
        estimated_transport_hours=transport_hours,
        transport_days=transport_days,
        required_min_shelf_life_days=required_shelf_life,
        avg_speed_kmh=speed,
        handling_buffer_hours=buffer_hours,
        max_distance_km=settings.redistribution_max_distance_km,
    )


def _compute_donor_protected_reserve(
    donor_pred: StockoutPredictionResponse,
    settings: Settings,
) -> int:
    """Minimum stock donor must retain to protect safety/minimum stock across horizon."""
    floor = max(donor_pred.safety_stock, donor_pred.minimum_stock)
    horizon_demand = math.ceil(
        donor_pred.forecast_daily_demand * settings.forecast_planning_horizon_days
    )
    return floor + horizon_demand


def _compute_receiver_shortage(
    db: Session,
    receiver_pred: StockoutPredictionResponse,
    as_of_date: date,
    settings: Settings,
) -> int:
    """Calculate receiver projected requirement over target window capped by max capacity."""
    target_days = settings.redistribution_receiver_target_days
    cutoff = as_of_date + timedelta(days=target_days)
    incoming_within_target = sum(
        s.quantity
        for s in db.scalars(
            select(IncomingShipment).where(
                IncomingShipment.facility_id == receiver_pred.facility_id,
                IncomingShipment.medicine_id == receiver_pred.medicine_id,
                IncomingShipment.status.in_(ACTIVE_SHIPMENT_STATUSES),
                IncomingShipment.expected_delivery_date > as_of_date,
                IncomingShipment.expected_delivery_date <= cutoff,
            )
        ).all()
    )

    required_units = (
        math.ceil(receiver_pred.forecast_daily_demand * target_days)
        + receiver_pred.minimum_stock
    )
    raw_shortage = max(
        0,
        required_units - receiver_pred.current_stock - incoming_within_target,
    )
    if raw_shortage == 0 and receiver_pred.current_stock < receiver_pred.minimum_stock:
        raw_shortage = receiver_pred.minimum_stock - receiver_pred.current_stock

    capacity_headroom = max(0, receiver_pred.max_capacity - receiver_pred.current_stock)
    return min(raw_shortage, capacity_headroom)


def _simulate_receiver_risk_after_transfer(
    db: Session,
    receiver_pred: StockoutPredictionResponse,
    transfer_qty: int,
    transport_days: int,
    as_of_date: date,
    settings: Settings,
) -> str:
    """Estimate receiver stockout risk category after proposed transfer arrives."""
    horizon = settings.forecast_planning_horizon_days
    shipments = db.scalars(
        select(IncomingShipment).where(
            IncomingShipment.facility_id == receiver_pred.facility_id,
            IncomingShipment.medicine_id == receiver_pred.medicine_id,
            IncomingShipment.status.in_(ACTIVE_SHIPMENT_STATUSES),
        )
    ).all()

    arrivals: dict[date, int] = defaultdict(int)
    for s in shipments:
        if s.expected_delivery_date > as_of_date:
            arrivals[s.expected_delivery_date] += s.quantity

    arrival_date = as_of_date + timedelta(days=transport_days)
    arrivals[arrival_date] += transfer_qty

    running = float(receiver_pred.current_stock)
    demand = receiver_pred.forecast_daily_demand
    post_arrival_min = None
    post_arrival_stockout = False

    for day in range(1, horizon + 1):
        sim_date = as_of_date + timedelta(days=day)
        running += arrivals.get(sim_date, 0)
        if demand > 0:
            running -= demand
        if running <= 0:
            running = 0.0
            if day >= transport_days:
                post_arrival_stockout = True
        if day >= transport_days:
            post_arrival_min = (
                running if post_arrival_min is None else min(post_arrival_min, running)
            )

    if post_arrival_min is None:
        post_arrival_min = running

    if post_arrival_stockout or post_arrival_min <= receiver_pred.safety_stock:
        return "CRITICAL"
    if post_arrival_min < receiver_pred.minimum_stock:
        return "HIGH"
    if post_arrival_min <= receiver_pred.minimum_stock * settings.risk_medium_min_stock_buffer_ratio:
        return "MEDIUM"
    return "SAFE"


def _parse_allocations(raw_json: str | None) -> list[BatchAllocationItem]:
    if not raw_json:
        return []
    try:
        items = json.loads(raw_json)
        return [BatchAllocationItem(**item) for item in items]
    except (ValueError, TypeError):
        return []


def _serialize_allocations(allocations: list[BatchAllocationItem]) -> str:
    return json.dumps(
        [
            {
                "batch_id": a.batch_id,
                "batch_number": a.batch_number,
                "expiry_date": a.expiry_date.isoformat(),
                "days_until_expiry": a.days_until_expiry,
                "quantity": a.quantity,
                "batch_status": a.batch_status,
            }
            for a in allocations
        ]
    )


def _trim_allocations_to_quantity(
    allocations: list[BatchAllocationItem],
    target_quantity: int,
) -> list[BatchAllocationItem]:
    """Trim FEFO batch allocations to match an adjusted approved quantity."""
    remaining = target_quantity
    trimmed: list[BatchAllocationItem] = []
    for item in allocations:
        if remaining <= 0:
            break
        take = min(item.quantity, remaining)
        if take > 0:
            trimmed.append(
                BatchAllocationItem(
                    batch_id=item.batch_id,
                    batch_number=item.batch_number,
                    expiry_date=item.expiry_date,
                    days_until_expiry=item.days_until_expiry,
                    quantity=take,
                    batch_status=item.batch_status,
                )
            )
            remaining -= take
    return trimmed


def _serialize_proposal(
    proposal: TransferProposal,
    inv_map: dict[tuple[int, int], Inventory] | None = None,
) -> TransferProposalResponse:
    allocations = _parse_allocations(proposal.batch_allocations_json)
    primary_batch = proposal.batch
    donor_inv = (
        inv_map.get((proposal.source_facility_id, proposal.medicine_id))
        if inv_map
        else None
    )
    receiver_inv = (
        inv_map.get((proposal.target_facility_id, proposal.medicine_id))
        if inv_map
        else None
    )

    return TransferProposalResponse(
        id=proposal.id,
        source_facility_id=proposal.source_facility_id,
        source_facility_code=proposal.source_facility.code,
        source_facility_name=proposal.source_facility.name,
        target_facility_id=proposal.target_facility_id,
        target_facility_code=proposal.target_facility.code,
        target_facility_name=proposal.target_facility.name,
        medicine_id=proposal.medicine_id,
        medicine_sku=proposal.medicine.sku,
        medicine_name=proposal.medicine.name,
        medicine_category=proposal.medicine.category,
        medicine_unit=proposal.medicine.unit,
        batch_id=proposal.batch_id,
        batch_number=(
            primary_batch.batch_number
            if primary_batch
            else (allocations[0].batch_number if allocations else None)
        ),
        batch_expiry_date=(
            primary_batch.expiry_date
            if primary_batch
            else (allocations[0].expiry_date if allocations else None)
        ),
        selected_batches=allocations,
        proposed_quantity=proposal.proposed_quantity,
        approved_quantity=proposal.approved_quantity,
        distance_km=proposal.distance_km,
        estimated_transport_hours=proposal.estimated_transport_hours,
        is_simulated_logistics=True,
        priority_score=proposal.priority_score,
        receiver_risk_before=proposal.receiver_risk_before,
        receiver_risk_after=proposal.receiver_risk_after,
        donor_stock_before=proposal.donor_stock_before,
        donor_stock_after=proposal.donor_stock_after,
        donor_safety_stock=donor_inv.safety_stock if donor_inv else 0,
        donor_minimum_stock=donor_inv.minimum_stock if donor_inv else 0,
        receiver_stock_before=proposal.receiver_stock_before,
        receiver_stock_after=proposal.receiver_stock_after,
        receiver_safety_stock=receiver_inv.safety_stock if receiver_inv else 0,
        receiver_minimum_stock=receiver_inv.minimum_stock if receiver_inv else 0,
        status=proposal.status.upper(),  # type: ignore[arg-type]
        explanation=proposal.reason or "",
        decision_notes=proposal.decision_notes,
        is_system_generated=proposal.is_system_generated,
        approved_at=proposal.approved_at,
        rejected_at=proposal.rejected_at,
        completed_at=proposal.completed_at,
        created_at=proposal.created_at,
        updated_at=proposal.updated_at,
    )


def _compute_priority_score(
    receiver: StockoutPredictionResponse,
    recommended_qty: int,
    receiver_shortage: int,
    allocated_batches: list[BatchAllocationItem],
    logistics: LogisticsEstimate,
) -> float:
    urgency = 35.0 if receiver.risk_category == "CRITICAL" else 25.0
    if (
        (receiver.days_of_stock_remaining is not None and receiver.days_of_stock_remaining <= 3)
        or (receiver.projected_days_until_stockout is not None and receiver.projected_days_until_stockout <= 3)
    ):
        urgency += 5.0
    urgency = min(40.0, urgency)

    coverage_ratio = min(1.0, recommended_qty / max(1, receiver_shortage))
    feasibility_score = 25.0 * coverage_ratio

    min_days_left = min(b.days_until_expiry for b in allocated_batches)
    if min_days_left <= 15:
        expiry_score = 20.0
    elif min_days_left <= 30:
        expiry_score = 15.0
    elif min_days_left <= 60:
        expiry_score = 8.0
    else:
        expiry_score = 3.0

    distance_ratio = max(0.0, 1.0 - (logistics.distance_km / max(1.0, logistics.max_distance_km)))
    transport_score = 15.0 * distance_ratio

    return round(urgency + feasibility_score + expiry_score + transport_score, 1)


def _get_active_reservations(
    db: Session,
    source_facility_id: int | None = None,
    medicine_id: int | None = None,
    exclude_proposal_id: int | None = None,
    include_manual_pending: bool = False,
) -> tuple[dict[tuple[int, int], int], dict[int, int]]:
    """Return donor/medicine and batch-level quantities locked by active proposals."""
    status_filter = func.lower(TransferProposal.status) == "approved"
    if include_manual_pending:
        status_filter = or_(
            status_filter,
            and_(
                func.lower(TransferProposal.status) == "pending",
                TransferProposal.is_system_generated.is_(False),
            ),
        )

    stmt = select(TransferProposal).where(status_filter)
    if source_facility_id is not None:
        stmt = stmt.where(TransferProposal.source_facility_id == source_facility_id)
    if medicine_id is not None:
        stmt = stmt.where(TransferProposal.medicine_id == medicine_id)
    if exclude_proposal_id is not None:
        stmt = stmt.where(TransferProposal.id != exclude_proposal_id)

    reserved_donor_med: dict[tuple[int, int], int] = defaultdict(int)
    reserved_batch_qty: dict[int, int] = defaultdict(int)

    for prop in db.scalars(stmt).all():
        qty = prop.approved_quantity or prop.proposed_quantity
        reserved_donor_med[(prop.source_facility_id, prop.medicine_id)] += qty
        allocs = _parse_allocations(prop.batch_allocations_json)
        if allocs:
            for a in allocs:
                reserved_batch_qty[a.batch_id] += a.quantity
        elif prop.batch_id:
            reserved_batch_qty[prop.batch_id] += qty

    return reserved_donor_med, reserved_batch_qty


def _evaluate_candidates(
    db: Session,
    as_of_date: date,
    settings: Settings,
    facility_id: int | None = None,
    medicine_id: int | None = None,
) -> tuple[list[dict], list[UnmetShortageNotice], set[int]]:
    """Pure computation of redistribution candidates and unmet shortages (never mutates DB)."""
    predictions = generate_predictions(db=db, as_of_date=as_of_date, settings=settings)
    batch_analyses = generate_expiry_analysis(db=db, as_of_date=as_of_date, settings=settings)
    facilities = {f.id: f for f in db.scalars(select(HealthcareFacility)).all()}

    # Reserve quantities already locked by APPROVED and manual PENDING proposals
    reserved_donor_med, reserved_batch_qty = _get_active_reservations(
        db=db, include_manual_pending=True
    )

    preds_by_med: dict[int, list[StockoutPredictionResponse]] = defaultdict(list)
    for p in predictions:
        preds_by_med[p.medicine_id].append(p)

    batches_by_fac_med: dict[tuple[int, int], list[BatchExpiryAnalysisResponse]] = defaultdict(list)
    for b in batch_analyses:
        batches_by_fac_med[(b.facility_id, b.medicine_id)].append(b)

    receivers = [p for p in predictions if p.risk_category in {"CRITICAL", "HIGH"}]
    receivers.sort(
        key=lambda r: (
            RISK_ORDER[r.risk_category],
            r.days_of_stock_remaining if r.days_of_stock_remaining is not None else 9999.0,
        )
    )

    # Track remaining donor surplus and batch availability across greedy allocation pass
    donor_remaining_surplus: dict[tuple[int, int], int] = {}
    batch_remaining_qty: dict[int, int] = {}
    potential_eligible_donors: set[int] = set()

    for med_id, med_preds in preds_by_med.items():
        if medicine_id is not None and med_id != medicine_id:
            continue
        for dp in med_preds:
            if dp.risk_category in {"CRITICAL", "HIGH"}:
                continue
            reserve = _compute_donor_protected_reserve(dp, settings)
            raw_surplus = max(0, dp.current_stock - reserve)
            available_surplus = max(0, raw_surplus - reserved_donor_med[(dp.facility_id, med_id)])
            donor_remaining_surplus[(dp.facility_id, med_id)] = available_surplus

            if raw_surplus > 0:
                has_usable_batch = any(
                    b.is_usable
                    and not b.is_expired
                    and not b.is_quarantined
                    and b.days_until_expiry >= settings.redistribution_min_remaining_shelf_life_days
                    and b.usable_quantity > 0
                    for b in batches_by_fac_med[(dp.facility_id, med_id)]
                )
                if has_usable_batch and (facility_id is None or dp.facility_id == facility_id):
                    potential_eligible_donors.add(dp.facility_id)

            if available_surplus > 0:
                for b in batches_by_fac_med[(dp.facility_id, med_id)]:
                    avail = max(0, b.usable_quantity - reserved_batch_qty[b.batch_id])
                    batch_remaining_qty[b.batch_id] = avail

    candidates: list[dict] = []
    unmet_shortages: list[UnmetShortageNotice] = []

    for rec in receivers:
        if medicine_id is not None and rec.medicine_id != medicine_id:
            continue

        receiver_shortage = _compute_receiver_shortage(db, rec, as_of_date, settings)
        if receiver_shortage <= 0:
            continue

        remaining_shortage = receiver_shortage
        rec_fac = facilities[rec.facility_id]
        rejection_reasons: list[str] = []

        scored_donors: list[tuple[float, dict]] = []
        for dp in preds_by_med.get(rec.medicine_id, []):
            if dp.facility_id == rec.facility_id:
                continue
            don_fac = facilities[dp.facility_id]
            surplus = donor_remaining_surplus.get((dp.facility_id, rec.medicine_id), 0)
            if dp.risk_category in {"CRITICAL", "HIGH"} or surplus <= 0:
                continue

            logistics = estimate_simulated_logistics(don_fac, rec_fac, settings)
            if logistics.distance_km > settings.redistribution_max_distance_km:
                rejection_reasons.append(
                    f"{don_fac.code} exceeds max transfer distance ({logistics.distance_km} km > {settings.redistribution_max_distance_km} km)"
                )
                continue

            raw_batches = batches_by_fac_med[(dp.facility_id, rec.medicine_id)]
            eligible_batches: list[BatchExpiryAnalysisResponse] = []
            for b in raw_batches:
                if not b.is_usable or b.is_expired or b.is_quarantined:
                    continue
                if batch_remaining_qty.get(b.batch_id, 0) <= 0:
                    continue
                if b.days_until_expiry < logistics.required_min_shelf_life_days:
                    rejection_reasons.append(
                        f"{don_fac.code} batch {b.batch_number} has insufficient shelf life ({b.days_until_expiry}d < {logistics.required_min_shelf_life_days}d required)"
                    )
                    continue
                eligible_batches.append(b)

            if not eligible_batches:
                continue

            eligible_batches.sort(key=lambda b: (b.expiry_date, b.batch_id))
            total_batch_avail = sum(batch_remaining_qty[b.batch_id] for b in eligible_batches)
            feasible_qty = min(surplus, total_batch_avail, remaining_shortage)
            if feasible_qty <= 0:
                continue

            allocations: list[BatchAllocationItem] = []
            need = feasible_qty
            for b in eligible_batches:
                if need <= 0:
                    break
                avail = batch_remaining_qty[b.batch_id]
                take = min(avail, need)
                if take > 0:
                    allocations.append(
                        BatchAllocationItem(
                            batch_id=b.batch_id,
                            batch_number=b.batch_number,
                            expiry_date=b.expiry_date,
                            days_until_expiry=b.days_until_expiry,
                            quantity=take,
                            batch_status=b.batch_status,
                        )
                    )
                    need -= take

            priority_score = _compute_priority_score(
                receiver=rec,
                recommended_qty=feasible_qty,
                receiver_shortage=receiver_shortage,
                allocated_batches=allocations,
                logistics=logistics,
            )
            scored_donors.append(
                (
                    priority_score,
                    {
                        "donor_pred": dp,
                        "donor_fac": don_fac,
                        "logistics": logistics,
                        "allocations": allocations,
                    },
                )
            )

        scored_donors.sort(key=lambda pair: -pair[0])

        matched_any = False
        for _score, item in scored_donors:
            if remaining_shortage <= 0:
                break
            dp: StockoutPredictionResponse = item["donor_pred"]
            logistics: LogisticsEstimate = item["logistics"]

            current_surplus = donor_remaining_surplus[(dp.facility_id, rec.medicine_id)]
            max_from_batches = sum(
                batch_remaining_qty[alloc.batch_id]
                for alloc in item["allocations"]
                if batch_remaining_qty[alloc.batch_id] > 0
            )
            qty = min(current_surplus, max_from_batches, remaining_shortage)
            if qty <= 0:
                continue

            re_allocs: list[BatchAllocationItem] = []
            need = qty
            for alloc in item["allocations"]:
                if need <= 0:
                    break
                avail = batch_remaining_qty[alloc.batch_id]
                take = min(avail, need)
                if take > 0:
                    re_allocs.append(
                        BatchAllocationItem(
                            batch_id=alloc.batch_id,
                            batch_number=alloc.batch_number,
                            expiry_date=alloc.expiry_date,
                            days_until_expiry=alloc.days_until_expiry,
                            quantity=take,
                            batch_status=alloc.batch_status,
                        )
                    )
                    batch_remaining_qty[alloc.batch_id] -= take
                    need -= take

            donor_remaining_surplus[(dp.facility_id, rec.medicine_id)] -= qty
            remaining_shortage -= qty
            matched_any = True
            if facility_id is None or dp.facility_id == facility_id:
                potential_eligible_donors.add(dp.facility_id)

            risk_after = _simulate_receiver_risk_after_transfer(
                db=db,
                receiver_pred=rec,
                transfer_qty=qty,
                transport_days=logistics.transport_days,
                as_of_date=as_of_date,
                settings=settings,
            )

            donor_reserve = _compute_donor_protected_reserve(dp, settings)
            donor_after = dp.current_stock - qty
            receiver_after = rec.current_stock + qty
            batch_summary = ", ".join(
                f"{a.batch_number} ({a.quantity} {rec.medicine_unit}, exp {a.expiry_date.isoformat()}, {a.days_until_expiry}d left)"
                for a in re_allocs
            )

            explanation = (
                f"Receiver need: {rec.facility_code} faces {rec.risk_category} stockout risk for "
                f"{rec.medicine_name} ({rec.current_stock} usable {rec.medicine_unit} vs safety "
                f"{rec.safety_stock} / min {rec.minimum_stock}; demand {rec.forecast_daily_demand}/day; "
                f"projected shortage {receiver_shortage} {rec.medicine_unit}). "
                f"Donor surplus: {dp.facility_code} holds {dp.current_stock} usable {rec.medicine_unit} "
                f"with protected reserve {donor_reserve} (safety/min {max(dp.safety_stock, dp.minimum_stock)} + "
                f"30d demand), leaving {current_surplus} {rec.medicine_unit} transferable surplus. "
                f"Selected batch(es): {batch_summary} — usable and meets required ≥{logistics.required_min_shelf_life_days}d "
                f"shelf life (transit + {settings.redistribution_transport_safety_buffer_days}d buffer). "
                f"Quantity ({qty} {rec.medicine_unit}) = min(donor surplus {current_surplus}, eligible batch qty, "
                f"shortage {receiver_shortage}). Simulated logistics: ~{logistics.distance_km} km / "
                f"{logistics.estimated_transport_hours}h transit. Impact: receiver risk {rec.risk_category} → {risk_after} "
                f"({rec.current_stock} → {receiver_after} {rec.medicine_unit}); donor stock {dp.current_stock} → {donor_after} "
                f"{rec.medicine_unit} (protected reserve {donor_reserve} intact)."
            )

            candidates.append(
                {
                    "source_facility_id": dp.facility_id,
                    "target_facility_id": rec.facility_id,
                    "medicine_id": rec.medicine_id,
                    "batch_id": re_allocs[0].batch_id,
                    "batch_allocations": re_allocs,
                    "proposed_quantity": qty,
                    "distance_km": logistics.distance_km,
                    "estimated_transport_hours": logistics.estimated_transport_hours,
                    "priority_score": _compute_priority_score(
                        rec, qty, receiver_shortage, re_allocs, logistics
                    ),
                    "receiver_risk_before": rec.risk_category,
                    "receiver_risk_after": risk_after,
                    "donor_stock_before": dp.current_stock,
                    "donor_stock_after": donor_after,
                    "receiver_stock_before": rec.current_stock,
                    "receiver_stock_after": receiver_after,
                    "explanation": explanation,
                }
            )

        if not matched_any:
            if facility_id is None or rec.facility_id == facility_id:
                reason_msg = (
                    "; ".join(dict.fromkeys(rejection_reasons))
                    if rejection_reasons
                    else "No other facility holds transferable surplus above its protected safety/minimum reserve."
                )
                unmet_shortages.append(
                    UnmetShortageNotice(
                        facility_id=rec.facility_id,
                        facility_code=rec.facility_code,
                        facility_name=rec.facility_name,
                        medicine_id=rec.medicine_id,
                        medicine_sku=rec.medicine_sku,
                        medicine_name=rec.medicine_name,
                        medicine_unit=rec.medicine_unit,
                        risk_category=rec.risk_category,
                        current_stock=rec.current_stock,
                        projected_shortage=receiver_shortage,
                        reason=reason_msg,
                    )
                )

    candidates.sort(key=lambda c: -c["priority_score"])
    return candidates, unmet_shortages, potential_eligible_donors


def _load_inv_map(db: Session) -> dict[tuple[int, int], Inventory]:
    return {
        (inv.facility_id, inv.medicine_id): inv
        for inv in db.scalars(select(Inventory)).all()
    }


def generate_redistribution_proposals(
    db: Session,
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> GenerateRedistributionResponse:
    """Generate and persist pending transfer proposals without modifying any inventory."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()

    candidates, unmet_shortages, _ = _evaluate_candidates(db, ref_date, cfg)

    # Clear stale system-generated pending proposals before inserting refreshed ones;
    # never touch approved, rejected, completed, or manually created proposals.
    db.execute(
        delete(TransferProposal).where(
            func.lower(TransferProposal.status) == "pending",
            TransferProposal.is_system_generated.is_(True),
        )
    )
    db.flush()

    existing_active = db.scalars(
        select(TransferProposal).where(
            func.lower(TransferProposal.status).in_(["pending", "approved"])
        )
    ).all()
    existing_keys = {
        (p.source_facility_id, p.target_facility_id, p.medicine_id)
        for p in existing_active
    }

    created_count = 0
    for c in candidates:
        key = (c["source_facility_id"], c["target_facility_id"], c["medicine_id"])
        if key in existing_keys:
            continue
        proposal = TransferProposal(
            source_facility_id=c["source_facility_id"],
            target_facility_id=c["target_facility_id"],
            medicine_id=c["medicine_id"],
            batch_id=c["batch_id"],
            batch_allocations_json=_serialize_allocations(c["batch_allocations"]),
            proposed_quantity=c["proposed_quantity"],
            approved_quantity=None,
            distance_km=c["distance_km"],
            estimated_transport_hours=c["estimated_transport_hours"],
            priority_score=c["priority_score"],
            receiver_risk_before=c["receiver_risk_before"],
            receiver_risk_after=c["receiver_risk_after"],
            donor_stock_before=c["donor_stock_before"],
            donor_stock_after=c["donor_stock_after"],
            receiver_stock_before=c["receiver_stock_before"],
            receiver_stock_after=c["receiver_stock_after"],
            status="pending",
            reason=c["explanation"],
            is_system_generated=True,
        )
        db.add(proposal)
        existing_keys.add(key)
        created_count += 1

    db.commit()

    proposals = list_proposals(db=db)
    return GenerateRedistributionResponse(
        generated_count=created_count,
        existing_pending_kept=sum(1 for p in proposals if p.status == "PENDING") - created_count,
        unmet_shortages_count=len(unmet_shortages),
        logistics_config={
            "is_simulated": True,
            "avg_speed_kmh": cfg.redistribution_avg_speed_kmh,
            "handling_buffer_hours": cfg.redistribution_handling_buffer_hours,
            "transport_safety_buffer_days": cfg.redistribution_transport_safety_buffer_days,
            "min_remaining_shelf_life_days": cfg.redistribution_min_remaining_shelf_life_days,
            "max_distance_km": cfg.redistribution_max_distance_km,
            "receiver_target_days": cfg.redistribution_receiver_target_days,
        },
        proposals=proposals,
        unmet_shortages=unmet_shortages,
    )


def list_proposals(
    db: Session,
    facility_id: int | None = None,
    donor_facility_id: int | None = None,
    receiver_facility_id: int | None = None,
    medicine_id: int | None = None,
    proposal_status: str | None = None,
    risk_category: str | None = None,
    search: str | None = None,
) -> list[TransferProposalResponse]:
    """List transfer proposals with optional filters."""
    stmt = (
        select(TransferProposal)
        .options(
            joinedload(TransferProposal.source_facility),
            joinedload(TransferProposal.target_facility),
            joinedload(TransferProposal.medicine),
            joinedload(TransferProposal.batch),
        )
        .order_by(TransferProposal.priority_score.desc(), TransferProposal.created_at.desc())
    )

    if facility_id is not None:
        stmt = stmt.where(
            (TransferProposal.source_facility_id == facility_id)
            | (TransferProposal.target_facility_id == facility_id)
        )
    if donor_facility_id is not None:
        stmt = stmt.where(TransferProposal.source_facility_id == donor_facility_id)
    if receiver_facility_id is not None:
        stmt = stmt.where(TransferProposal.target_facility_id == receiver_facility_id)
    if medicine_id is not None:
        stmt = stmt.where(TransferProposal.medicine_id == medicine_id)
    if proposal_status:
        stmt = stmt.where(func.lower(TransferProposal.status) == proposal_status.lower().strip())
    if risk_category:
        stmt = stmt.where(
            func.upper(TransferProposal.receiver_risk_before) == risk_category.upper().strip()
        )

    proposals = db.scalars(stmt).all()
    inv_map = _load_inv_map(db)
    search_lower = search.strip().lower() if search else None

    results: list[TransferProposalResponse] = []
    for p in proposals:
        if search_lower:
            haystack = (
                f"{p.source_facility.code} {p.source_facility.name} "
                f"{p.target_facility.code} {p.target_facility.name} "
                f"{p.medicine.sku} {p.medicine.name}"
            ).lower()
            if search_lower not in haystack:
                continue
        results.append(_serialize_proposal(p, inv_map))

    return results


def get_proposal(db: Session, proposal_id: int) -> TransferProposalResponse:
    """Fetch a single transfer proposal by ID."""
    proposal = db.scalar(
        select(TransferProposal)
        .where(TransferProposal.id == proposal_id)
        .options(
            joinedload(TransferProposal.source_facility),
            joinedload(TransferProposal.target_facility),
            joinedload(TransferProposal.medicine),
            joinedload(TransferProposal.batch),
        )
    )
    if not proposal:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transfer proposal not found",
        )
    return _serialize_proposal(proposal, _load_inv_map(db))


def get_redistribution_summary(
    db: Session,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> RedistributionSummaryResponse:
    """Return redistribution KPI summary, unmet shortages, and recent transfer history."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()

    proposals = list_proposals(db=db, facility_id=facility_id, medicine_id=medicine_id)
    predictions = generate_predictions(
        db=db, facility_id=facility_id, medicine_id=medicine_id, as_of_date=ref_date, settings=cfg
    )
    _, unmet_shortages, eligible_donor_ids = _evaluate_candidates(
        db=db,
        as_of_date=ref_date,
        settings=cfg,
        facility_id=facility_id,
        medicine_id=medicine_id,
    )

    pending = [p for p in proposals if p.status == "PENDING"]
    approved = [p for p in proposals if p.status == "APPROVED"]
    rejected = [p for p in proposals if p.status == "REJECTED"]
    completed = [p for p in proposals if p.status == "COMPLETED"]

    # Also include donors actively backing pending/approved proposals matching filters
    for prop in pending + approved:
        if facility_id is None or prop.source_facility_id == facility_id:
            eligible_donor_ids.add(prop.source_facility_id)

    history_stmt = select(TransferHistory).order_by(TransferHistory.completed_at.desc())
    if facility_id is not None:
        history_stmt = history_stmt.where(
            (TransferHistory.source_facility_id == facility_id)
            | (TransferHistory.target_facility_id == facility_id)
        )
    if medicine_id is not None:
        history_stmt = history_stmt.where(TransferHistory.medicine_id == medicine_id)
    history_rows = db.scalars(history_stmt.limit(10)).all()

    fac_map = {f.id: f.code for f in db.scalars(select(HealthcareFacility)).all()}
    med_map = {m.id: (m.sku, m.name) for m in db.scalars(select(Medicine)).all()}

    recent_history = [
        TransferHistoryResponse(
            id=h.id,
            proposal_id=h.proposal_id,
            source_facility_code=fac_map.get(h.source_facility_id, str(h.source_facility_id)),
            target_facility_code=fac_map.get(h.target_facility_id, str(h.target_facility_id)),
            medicine_sku=med_map.get(h.medicine_id, ("", ""))[0],
            medicine_name=med_map.get(h.medicine_id, ("", ""))[1],
            transferred_quantity=h.transferred_quantity,
            donor_stock_before=h.donor_stock_before,
            donor_stock_after=h.donor_stock_after,
            receiver_stock_before=h.receiver_stock_before,
            receiver_stock_after=h.receiver_stock_after,
            notes=h.notes,
            completed_at=h.completed_at,
        )
        for h in history_rows
    ]

    return RedistributionSummaryResponse(
        pending_count=len(pending),
        approved_count=len(approved),
        rejected_count=len(rejected),
        completed_count=len(completed),
        critical_shortages_count=sum(1 for p in predictions if p.risk_category == "CRITICAL"),
        high_shortages_count=sum(1 for p in predictions if p.risk_category == "HIGH"),
        eligible_donor_facilities_count=len(eligible_donor_ids),
        potential_units_transferable=sum(p.proposed_quantity for p in pending)
        + sum(p.approved_quantity or p.proposed_quantity for p in approved),
        completed_units_transferred=sum(p.approved_quantity or p.proposed_quantity for p in completed),
        unmet_shortages_count=len(unmet_shortages),
        unmet_shortages=unmet_shortages,
        logistics_assumptions={
            "is_simulated": True,
            "avg_speed_kmh": cfg.redistribution_avg_speed_kmh,
            "handling_buffer_hours": cfg.redistribution_handling_buffer_hours,
            "transport_safety_buffer_days": cfg.redistribution_transport_safety_buffer_days,
            "min_remaining_shelf_life_days": cfg.redistribution_min_remaining_shelf_life_days,
            "max_distance_km": cfg.redistribution_max_distance_km,
        },
        recent_history=recent_history,
    )


def _validate_transfer_feasibility(
    db: Session,
    proposal: TransferProposal,
    transfer_qty: int,
    as_of_date: date,
    settings: Settings,
    check_receiver_shortage: bool = True,
    shortage_conflict_status: int = status.HTTP_409_CONFLICT,
) -> tuple[
    Inventory,
    Inventory,
    list[tuple[MedicineBatch, int]],
    StockoutPredictionResponse,
    StockoutPredictionResponse,
    LogisticsEstimate,
]:
    """Revalidate donor reserve, competing approved reservations, batches, and receiver need."""
    if transfer_qty <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Transfer quantity must be greater than 0",
        )

    donor_inv = db.scalar(
        select(Inventory).where(
            Inventory.facility_id == proposal.source_facility_id,
            Inventory.medicine_id == proposal.medicine_id,
        )
    )
    receiver_inv = db.scalar(
        select(Inventory).where(
            Inventory.facility_id == proposal.target_facility_id,
            Inventory.medicine_id == proposal.medicine_id,
        )
    )
    if not donor_inv or not receiver_inv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Donor or receiver inventory record no longer exists",
        )

    if receiver_inv.quantity_on_hand + transfer_qty > receiver_inv.max_capacity:
        raise HTTPException(
            status_code=shortage_conflict_status,
            detail=(
                f"Transfer quantity ({transfer_qty}) exceeds receiver max capacity "
                f"({receiver_inv.max_capacity - receiver_inv.quantity_on_hand} headroom remaining)"
            ),
        )

    # Check other APPROVED proposals locking the same donor/medicine or batches
    other_donor_reserved_map, other_batch_reserved_map = _get_active_reservations(
        db=db,
        source_facility_id=proposal.source_facility_id,
        medicine_id=proposal.medicine_id,
        exclude_proposal_id=proposal.id,
        include_manual_pending=False,
    )
    other_donor_reserved = other_donor_reserved_map.get(
        (proposal.source_facility_id, proposal.medicine_id), 0
    )

    # Check live donor protected reserve
    donor_preds = generate_predictions(
        db=db,
        facility_id=proposal.source_facility_id,
        medicine_id=proposal.medicine_id,
        as_of_date=as_of_date,
        settings=settings,
    )
    receiver_preds = generate_predictions(
        db=db,
        facility_id=proposal.target_facility_id,
        medicine_id=proposal.medicine_id,
        as_of_date=as_of_date,
        settings=settings,
    )
    if not donor_preds or not receiver_preds:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to evaluate live donor or receiver stock posture",
        )
    donor_pred = donor_preds[0]
    receiver_pred = receiver_preds[0]

    # Revalidate receiver shortage / requirement
    if check_receiver_shortage:
        live_shortage = _compute_receiver_shortage(db, receiver_pred, as_of_date, settings)
        if receiver_pred.risk_category not in {"CRITICAL", "HIGH"} or live_shortage <= 0:
            raise HTTPException(
                status_code=shortage_conflict_status,
                detail=(
                    f"Receiver {receiver_pred.facility_code} no longer has a CRITICAL/HIGH "
                    f"shortage (current risk: {receiver_pred.risk_category}, shortage: {live_shortage})"
                ),
            )
        if transfer_qty > live_shortage:
            raise HTTPException(
                status_code=shortage_conflict_status,
                detail=(
                    f"Transfer quantity ({transfer_qty}) exceeds receiver's current "
                    f"projected shortage ({live_shortage})"
                ),
            )

    protected_reserve = _compute_donor_protected_reserve(donor_pred, settings)
    live_surplus = max(0, donor_pred.current_stock - protected_reserve - other_donor_reserved)
    available_on_hand = max(0, donor_inv.quantity_on_hand - other_donor_reserved)

    if transfer_qty > live_surplus:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Transfer quantity ({transfer_qty}) violates donor protected reserve or competing "
                f"approved reservations (usable={donor_pred.current_stock}, protected={protected_reserve}, "
                f"other_approved={other_donor_reserved}, available_surplus={live_surplus})"
            ),
        )

    if transfer_qty > available_on_hand:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Transfer quantity ({transfer_qty}) exceeds unreserved donor inventory on hand "
                f"({available_on_hand})"
            ),
        )

    # Revalidate batch allocations & shelf life against unreserved batch quantities
    source_fac = db.get(HealthcareFacility, proposal.source_facility_id)
    target_fac = db.get(HealthcareFacility, proposal.target_facility_id)
    logistics = estimate_simulated_logistics(source_fac, target_fac, settings)

    allocs = _parse_allocations(proposal.batch_allocations_json)
    batch_plan: list[tuple[MedicineBatch, int]] = []

    if allocs:
        trimmed = _trim_allocations_to_quantity(allocs, transfer_qty)
        allocated_sum = sum(a.quantity for a in trimmed)
        if allocated_sum < transfer_qty:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Requested quantity ({transfer_qty}) exceeds allocated batch quantities "
                    f"({allocated_sum})"
                ),
            )
        for a in trimmed:
            batch = db.get(MedicineBatch, a.batch_id)
            if (
                not batch
                or batch.facility_id != proposal.source_facility_id
                or batch.medicine_id != proposal.medicine_id
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Allocated batch {a.batch_number} is no longer valid for donor",
                )
            days_left = (batch.expiry_date - as_of_date).days
            if batch.status not in USABLE_BATCH_STATUSES or batch.expiry_date <= as_of_date:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Batch {batch.batch_number} is expired, quarantined, or ineligible "
                        f"({batch.status})"
                    ),
                )
            if days_left < logistics.required_min_shelf_life_days:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Batch {batch.batch_number} no longer meets shelf-life requirement "
                        f"({days_left}d < {logistics.required_min_shelf_life_days}d)"
                    ),
                )
            reserved_for_batch = other_batch_reserved_map.get(batch.id, 0)
            unreserved_batch_qty = max(0, batch.quantity - reserved_for_batch)
            if unreserved_batch_qty < a.quantity:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Batch {batch.batch_number} has insufficient unreserved quantity "
                        f"(on_hand={batch.quantity}, other_approved={reserved_for_batch}, "
                        f"available={unreserved_batch_qty}, requested={a.quantity})"
                    ),
                )
            batch_plan.append((batch, a.quantity))
    elif proposal.batch_id:
        batch = db.get(MedicineBatch, proposal.batch_id)
        if not batch or batch.status not in USABLE_BATCH_STATUSES or batch.expiry_date <= as_of_date:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Selected batch is expired, quarantined, or unavailable",
            )
        days_left = (batch.expiry_date - as_of_date).days
        if days_left < logistics.required_min_shelf_life_days:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Batch {batch.batch_number} has insufficient remaining shelf life",
            )
        reserved_for_batch = other_batch_reserved_map.get(batch.id, 0)
        unreserved_batch_qty = max(0, batch.quantity - reserved_for_batch)
        if unreserved_batch_qty < transfer_qty:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Transfer quantity ({transfer_qty}) exceeds unreserved batch quantity "
                    f"({unreserved_batch_qty})"
                ),
            )
        batch_plan.append((batch, transfer_qty))
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Proposal has no eligible source batch assigned",
        )

    return donor_inv, receiver_inv, batch_plan, donor_pred, receiver_pred, logistics


def approve_proposal(
    db: Session,
    proposal_id: int,
    approved_quantity: int | None = None,
    decision_notes: str | None = None,
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> TransferProposalResponse:
    """Approve a pending transfer proposal without mutating inventory."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()

    proposal = db.get(TransferProposal, proposal_id)
    if not proposal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer proposal not found")

    if proposal.status.lower() != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only PENDING proposals can be approved (current status: {proposal.status.upper()})",
        )

    effective_qty = approved_quantity if approved_quantity is not None else proposal.proposed_quantity
    _, _, batch_plan, donor_pred, receiver_pred, logistics = _validate_transfer_feasibility(
        db=db,
        proposal=proposal,
        transfer_qty=effective_qty,
        as_of_date=ref_date,
        settings=cfg,
        check_receiver_shortage=True,
        shortage_conflict_status=status.HTTP_422_UNPROCESSABLE_ENTITY,
    )

    now = datetime.now(timezone.utc)
    proposal.approved_quantity = effective_qty
    proposal.status = "approved"
    proposal.approved_at = now
    proposal.updated_at = now
    if decision_notes:
        proposal.decision_notes = decision_notes

    # Recalculate projected post-transfer impact when approved quantity is set/overridden
    proposal.donor_stock_before = donor_pred.current_stock
    proposal.donor_stock_after = donor_pred.current_stock - effective_qty
    proposal.receiver_stock_before = receiver_pred.current_stock
    proposal.receiver_stock_after = receiver_pred.current_stock + effective_qty
    proposal.receiver_risk_before = receiver_pred.risk_category
    proposal.receiver_risk_after = _simulate_receiver_risk_after_transfer(
        db=db,
        receiver_pred=receiver_pred,
        transfer_qty=effective_qty,
        transport_days=logistics.transport_days,
        as_of_date=ref_date,
        settings=cfg,
    )

    if effective_qty != proposal.proposed_quantity:
        donor_reserve = _compute_donor_protected_reserve(donor_pred, cfg)
        batch_summary = ", ".join(
            f"{b.batch_number} ({qty} {receiver_pred.medicine_unit})"
            for b, qty in batch_plan
        )
        proposal.reason = (
            f"Approved quantity adjusted to {effective_qty} {receiver_pred.medicine_unit} "
            f"(originally recommended {proposal.proposed_quantity}). "
            f"Allocated batch(es): {batch_summary}. "
            f"Impact: receiver risk {proposal.receiver_risk_before} → {proposal.receiver_risk_after} "
            f"({proposal.receiver_stock_before} → {proposal.receiver_stock_after} {receiver_pred.medicine_unit}); "
            f"donor stock {proposal.donor_stock_before} → {proposal.donor_stock_after} "
            f"{receiver_pred.medicine_unit} (protected reserve {donor_reserve} intact)."
        )

    if proposal.batch_allocations_json:
        trimmed = _trim_allocations_to_quantity(
            _parse_allocations(proposal.batch_allocations_json), effective_qty
        )
        proposal.batch_allocations_json = _serialize_allocations(trimmed)

    db.commit()
    return get_proposal(db, proposal_id)


def reject_proposal(
    db: Session,
    proposal_id: int,
    decision_notes: str | None = None,
) -> TransferProposalResponse:
    """Reject a pending or approved transfer proposal without mutating inventory."""
    proposal = db.get(TransferProposal, proposal_id)
    if not proposal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer proposal not found")

    if proposal.status.lower() not in {"pending", "approved"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot reject proposal in {proposal.status.upper()} status",
        )

    now = datetime.now(timezone.utc)
    proposal.status = "rejected"
    proposal.rejected_at = now
    proposal.updated_at = now
    if decision_notes:
        proposal.decision_notes = decision_notes

    db.commit()
    return get_proposal(db, proposal_id)


def _build_target_batch_number(source_batch_number: str, proposal_id: int) -> str:
    """Create unique target batch number safely bounded within String(64)."""
    suffix = f"-TR{proposal_id}"
    max_prefix_len = max(1, 64 - len(suffix))
    return f"{source_batch_number[:max_prefix_len]}{suffix}"


def complete_proposal(
    db: Session,
    proposal_id: int,
    notes: str | None = None,
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> TransferProposalResponse:
    """Execute an APPROVED transfer inside an atomic transaction with full revalidation."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()
    now = datetime.now(timezone.utc)

    try:
        # Atomic conditional state transition first to acquire write lock & prevent duplicate completion
        lock_result = db.execute(
            update(TransferProposal)
            .where(
                TransferProposal.id == proposal_id,
                func.lower(TransferProposal.status) == "approved",
            )
            .values(status="completed", completed_at=now, updated_at=now)
        )
        if lock_result.rowcount != 1:
            existing = db.get(TransferProposal, proposal_id)
            if not existing:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Transfer proposal not found",
                )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Only APPROVED proposals can be completed (current status: {existing.status.upper()})",
            )

        proposal = db.get(TransferProposal, proposal_id)
        assert proposal is not None
        transfer_qty = proposal.approved_quantity or proposal.proposed_quantity

        donor_inv, receiver_inv, batch_plan, _donor_pred, receiver_pred, logistics = (
            _validate_transfer_feasibility(
                db=db,
                proposal=proposal,
                transfer_qty=transfer_qty,
                as_of_date=ref_date,
                settings=cfg,
                check_receiver_shortage=True,
                shortage_conflict_status=status.HTTP_409_CONFLICT,
            )
        )

        donor_before = donor_inv.quantity_on_hand
        receiver_before = receiver_inv.quantity_on_hand

        # Deduct donor batches & create transferred batches at receiver
        for donor_batch, alloc_qty in batch_plan:
            donor_batch.quantity -= alloc_qty
            if donor_batch.quantity == 0:
                donor_batch.status = "depleted"

            target_batch_num = _build_target_batch_number(donor_batch.batch_number, proposal.id)
            existing_target_batch = db.scalar(
                select(MedicineBatch).where(
                    MedicineBatch.facility_id == proposal.target_facility_id,
                    MedicineBatch.medicine_id == proposal.medicine_id,
                    MedicineBatch.batch_number == target_batch_num,
                )
            )
            if existing_target_batch:
                existing_target_batch.quantity += alloc_qty
            else:
                db.add(
                    MedicineBatch(
                        facility_id=proposal.target_facility_id,
                        medicine_id=proposal.medicine_id,
                        batch_number=target_batch_num,
                        quantity=alloc_qty,
                        manufacture_date=donor_batch.manufacture_date,
                        expiry_date=donor_batch.expiry_date,
                        supplier_name=donor_batch.supplier_name,
                        status=(
                            "near_expiry"
                            if (donor_batch.expiry_date - ref_date).days <= cfg.expiry_high_days
                            else "active"
                        ),
                    )
                )

        donor_inv.quantity_on_hand -= transfer_qty
        donor_inv.last_updated = now

        receiver_inv.quantity_on_hand += transfer_qty
        receiver_inv.last_updated = now

        proposal.donor_stock_before = donor_before
        proposal.donor_stock_after = donor_inv.quantity_on_hand
        proposal.receiver_stock_before = receiver_before
        proposal.receiver_stock_after = receiver_inv.quantity_on_hand
        proposal.receiver_risk_after = _simulate_receiver_risk_after_transfer(
            db=db,
            receiver_pred=receiver_pred,
            transfer_qty=transfer_qty,
            transport_days=logistics.transport_days,
            as_of_date=ref_date,
            settings=cfg,
        )
        if notes:
            proposal.decision_notes = notes

        db.add(
            TransferHistory(
                proposal_id=proposal.id,
                source_facility_id=proposal.source_facility_id,
                target_facility_id=proposal.target_facility_id,
                medicine_id=proposal.medicine_id,
                batch_allocations_json=proposal.batch_allocations_json,
                transferred_quantity=transfer_qty,
                donor_stock_before=donor_before,
                donor_stock_after=donor_inv.quantity_on_hand,
                receiver_stock_before=receiver_before,
                receiver_stock_after=receiver_inv.quantity_on_hand,
                notes=notes,
                completed_at=now,
            )
        )

        db.commit()
    except Exception:
        db.rollback()
        raise

    return get_proposal(db, proposal_id)
