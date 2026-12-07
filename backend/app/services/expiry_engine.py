"""Medicine expiry monitoring, FEFO prioritization, and wastage prediction engine."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.db.models import ConsumptionHistory, MedicineBatch
from app.schemas.expiry import (
    BatchExpiryAnalysisResponse,
    BatchExpiryDetailResponse,
    ExpiryRiskCategory,
    ExpirySummaryResponse,
    ExpiryWindowBucket,
    ExpiryWindowMetric,
    FacilityFefoSibling,
    RecommendedActionType,
)
from app.services.stockout_engine import USABLE_BATCH_STATUSES, _compute_demand_metrics

EXPIRY_RISK_ORDER: dict[ExpiryRiskCategory, int] = {
    "EXPIRED": 0,
    "CRITICAL": 1,
    "HIGH": 2,
    "MEDIUM": 3,
    "LOW": 4,
}

WINDOW_DEFINITIONS: list[tuple[ExpiryWindowBucket, str]] = [
    ("expired", "Expired"),
    ("within_7d", "0–7 Days"),
    ("within_15d", "8–15 Days"),
    ("within_30d", "16–30 Days"),
    ("within_60d", "31–60 Days"),
    ("beyond_60d", "> 60 Days"),
]


def _classify_expiry_window(days_until_expiry: int, is_expired: bool) -> ExpiryWindowBucket:
    if is_expired or days_until_expiry <= 0:
        return "expired"
    if days_until_expiry <= 7:
        return "within_7d"
    if days_until_expiry <= 15:
        return "within_15d"
    if days_until_expiry <= 30:
        return "within_30d"
    if days_until_expiry <= 60:
        return "within_60d"
    return "beyond_60d"


def _classify_expiry_risk(
    days_until_expiry: int,
    is_expired: bool,
    is_quarantined: bool,
    potential_wastage: float,
    settings: Settings,
) -> ExpiryRiskCategory:
    if is_expired:
        return "EXPIRED"

    if is_quarantined:
        return "CRITICAL" if days_until_expiry <= settings.expiry_critical_days else "HIGH"

    if days_until_expiry <= 7 or (
        days_until_expiry <= settings.expiry_critical_days and potential_wastage > 0
    ):
        return "CRITICAL"

    if days_until_expiry <= settings.expiry_critical_days or (
        days_until_expiry <= settings.expiry_high_days and potential_wastage > 0
    ):
        return "HIGH"

    if (
        days_until_expiry <= settings.expiry_high_days
        or (days_until_expiry <= settings.expiry_medium_days and potential_wastage > 0)
        or potential_wastage > 0
    ):
        return "MEDIUM"

    return "LOW"


def _build_batch_recommendations(
    batch: MedicineBatch,
    days_until_expiry: int,
    is_expired: bool,
    is_quarantined: bool,
    is_usable: bool,
    fefo_priority: int | None,
    usable_batches_count: int,
    forecast_daily_demand: float,
    consumed_before_expiry: float,
    potential_wastage: float,
) -> tuple[RecommendedActionType, str, list[str]]:
    unit = batch.medicine.unit
    med_name = batch.medicine.name
    fac_code = batch.facility.code

    if is_expired:
        action: RecommendedActionType = "authorized_disposal"
        explanation = (
            f"Batch {batch.batch_number} ({batch.quantity} {unit} of {med_name}) at {fac_code} "
            f"expired on {batch.expiry_date.isoformat()} and is excluded from usable inventory."
        )
        recs = [
            f"Exclude {batch.quantity} {unit} from active dispensing and FEFO queue.",
            "Segregate expired stock into locked quarantine and schedule authorized disposal.",
        ]
        return action, explanation, recs

    if is_quarantined:
        action = "quarantine_review"
        explanation = (
            f"Batch {batch.batch_number} ({batch.quantity} {unit} of {med_name}) at {fac_code} "
            f"is quarantined (expires {batch.expiry_date.isoformat()}) and excluded from usable stock."
        )
        recs = [
            "Hold batch under QA quarantine; do not include in FEFO dispensing.",
            "Complete QA disposition or authorized disposal review before expiry.",
        ]
        return action, explanation, recs

    if not is_usable or batch.quantity == 0:
        action = "monitor_fefo"
        explanation = f"Batch {batch.batch_number} has 0 usable {unit} remaining (status: {batch.status})."
        return action, explanation, ["No usable stock remaining in this batch."]

    if potential_wastage > 0:
        action = "propose_redistribution"
        explanation = (
            f"FEFO Rank #{fefo_priority} of {usable_batches_count} usable batches at {fac_code}. "
            f"At {forecast_daily_demand} {unit}/day, ~{consumed_before_expiry} {unit} will be "
            f"dispensed before expiry in {days_until_expiry}d ({batch.expiry_date.isoformat()}), "
            f"leaving ~{potential_wastage} {unit} at risk of expiry wastage."
        )
        recs = [
            f"Prioritize FEFO dispensing (Rank #{fefo_priority}) ahead of later-expiring batches.",
            f"Proposal only: consider redistributing up to {int(np.floor(potential_wastage))} {unit} "
            f"to higher-demand facilities before {batch.expiry_date.isoformat()}.",
        ]
        if days_until_expiry <= 15:
            recs.append(
                "Prepare authorized disposal workflow if unused remainder cannot be redistributed in time."
            )
        return action, explanation, recs

    if days_until_expiry <= 30:
        action = "prioritize_fefo_dispensing"
        explanation = (
            f"FEFO Rank #{fefo_priority} of {usable_batches_count} usable batches at {fac_code}. "
            f"Expires in {days_until_expiry}d ({batch.expiry_date.isoformat()}), but projected demand "
            f"({forecast_daily_demand} {unit}/day) is expected to consume all {batch.quantity} {unit} before expiry."
        )
        recs = [
            f"Maintain strict FEFO Rank #{fefo_priority} dispensing to ensure zero wastage.",
        ]
        return action, explanation, recs

    action = "monitor_fefo"
    explanation = (
        f"FEFO Rank #{fefo_priority} of {usable_batches_count} usable batches at {fac_code}. "
        f"{days_until_expiry}d shelf life remaining; projected full utilization before expiry."
    )
    recs = [f"Keep in standard FEFO rotation (Rank #{fefo_priority})."]
    return action, explanation, recs


def evaluate_facility_medicine_batches(
    batches: list[MedicineBatch],
    consumption_records: list[ConsumptionHistory],
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> list[BatchExpiryAnalysisResponse]:
    """Evaluate all batches for one (facility, medicine) pair using deterministic FEFO allocation."""
    if not batches:
        return []

    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()
    demand = _compute_demand_metrics(consumption_records, ref_date, cfg)
    forecast_daily = demand["forecast_daily_demand"]

    # Partition usable vs non-usable batches
    usable_batches: list[MedicineBatch] = []
    non_usable_batches: list[MedicineBatch] = []

    for batch in batches:
        is_expired = batch.expiry_date <= ref_date or batch.status == "expired"
        is_quarantined = batch.status == "quarantined"
        is_usable = (
            not is_expired
            and not is_quarantined
            and batch.status in USABLE_BATCH_STATUSES
            and batch.quantity > 0
        )
        if is_usable:
            usable_batches.append(batch)
        else:
            non_usable_batches.append(batch)

    # FEFO sort: earliest expiry date first, tie-break by id
    usable_batches.sort(key=lambda b: (b.expiry_date, b.id))
    facility_usable_total = sum(b.quantity for b in usable_batches)
    usable_count = len(usable_batches)
    total_batches_count = len(batches)

    results: list[BatchExpiryAnalysisResponse] = []

    # Sequential deterministic FEFO consumption cursor in days from ref_date
    time_cursor_days = 0.0

    for rank_idx, batch in enumerate(usable_batches, start=1):
        days_left = (batch.expiry_date - ref_date).days
        shelf_life_days = float(max(0, days_left))

        if forecast_daily <= 0 or time_cursor_days >= shelf_life_days:
            consumed = 0.0
        else:
            dispensing_window = shelf_life_days - time_cursor_days
            max_consumable = dispensing_window * forecast_daily
            consumed = min(float(batch.quantity), max_consumable)
            time_cursor_days += consumed / forecast_daily

        consumed_rounded = round(consumed, 2)
        remaining_rounded = round(max(0.0, float(batch.quantity) - consumed), 2)
        wastage_value = round(remaining_rounded * float(batch.medicine.unit_cost), 2)

        risk_category = _classify_expiry_risk(
            days_until_expiry=days_left,
            is_expired=False,
            is_quarantined=False,
            potential_wastage=remaining_rounded,
            settings=cfg,
        )
        action, explanation, recs = _build_batch_recommendations(
            batch=batch,
            days_until_expiry=days_left,
            is_expired=False,
            is_quarantined=False,
            is_usable=True,
            fefo_priority=rank_idx,
            usable_batches_count=usable_count,
            forecast_daily_demand=forecast_daily,
            consumed_before_expiry=consumed_rounded,
            potential_wastage=remaining_rounded,
        )

        results.append(
            BatchExpiryAnalysisResponse(
                batch_id=batch.id,
                batch_number=batch.batch_number,
                facility_id=batch.facility_id,
                facility_code=batch.facility.code,
                facility_name=batch.facility.name,
                medicine_id=batch.medicine_id,
                medicine_sku=batch.medicine.sku,
                medicine_name=batch.medicine.name,
                medicine_category=batch.medicine.category,
                medicine_unit=batch.medicine.unit,
                unit_cost=batch.medicine.unit_cost,
                manufacture_date=batch.manufacture_date,
                expiry_date=batch.expiry_date,
                days_until_expiry=days_left,
                expiry_window=_classify_expiry_window(days_left, is_expired=False),
                batch_status=batch.status,
                is_expired=False,
                is_quarantined=False,
                is_usable=True,
                batch_quantity=batch.quantity,
                usable_quantity=batch.quantity,
                excluded_quantity=0,
                fefo_priority=rank_idx,
                facility_usable_total=facility_usable_total,
                facility_batches_count=total_batches_count,
                forecast_daily_demand=forecast_daily,
                avg_7d_consumption=demand["avg_7d"],
                avg_30d_consumption=demand["avg_30d"],
                estimated_consumed_before_expiry=consumed_rounded,
                estimated_remaining_at_expiry=remaining_rounded,
                potential_wastage=remaining_rounded,
                potential_wastage_value=wastage_value,
                risk_category=risk_category,
                recommended_action=action,
                explanation=explanation,
                recommendations=recs,
            )
        )

    for batch in non_usable_batches:
        days_left = (batch.expiry_date - ref_date).days
        is_expired = batch.expiry_date <= ref_date or batch.status == "expired"
        is_quarantined = batch.status == "quarantined"
        qty = max(0, int(batch.quantity))
        wastage = float(qty) if (is_expired or is_quarantined) else 0.0
        wastage_val = round(wastage * float(batch.medicine.unit_cost), 2)

        risk_category = _classify_expiry_risk(
            days_until_expiry=days_left,
            is_expired=is_expired,
            is_quarantined=is_quarantined,
            potential_wastage=wastage,
            settings=cfg,
        )
        action, explanation, recs = _build_batch_recommendations(
            batch=batch,
            days_until_expiry=days_left,
            is_expired=is_expired,
            is_quarantined=is_quarantined,
            is_usable=False,
            fefo_priority=None,
            usable_batches_count=usable_count,
            forecast_daily_demand=forecast_daily,
            consumed_before_expiry=0.0,
            potential_wastage=wastage,
        )

        results.append(
            BatchExpiryAnalysisResponse(
                batch_id=batch.id,
                batch_number=batch.batch_number,
                facility_id=batch.facility_id,
                facility_code=batch.facility.code,
                facility_name=batch.facility.name,
                medicine_id=batch.medicine_id,
                medicine_sku=batch.medicine.sku,
                medicine_name=batch.medicine.name,
                medicine_category=batch.medicine.category,
                medicine_unit=batch.medicine.unit,
                unit_cost=batch.medicine.unit_cost,
                manufacture_date=batch.manufacture_date,
                expiry_date=batch.expiry_date,
                days_until_expiry=days_left,
                expiry_window=_classify_expiry_window(days_left, is_expired=is_expired),
                batch_status=batch.status,
                is_expired=is_expired,
                is_quarantined=is_quarantined,
                is_usable=False,
                batch_quantity=qty,
                usable_quantity=0,
                excluded_quantity=qty,
                fefo_priority=None,
                facility_usable_total=facility_usable_total,
                facility_batches_count=total_batches_count,
                forecast_daily_demand=forecast_daily,
                avg_7d_consumption=demand["avg_7d"],
                avg_30d_consumption=demand["avg_30d"],
                estimated_consumed_before_expiry=0.0,
                estimated_remaining_at_expiry=wastage,
                potential_wastage=wastage,
                potential_wastage_value=wastage_val,
                risk_category=risk_category,
                recommended_action=action,
                explanation=explanation,
                recommendations=recs,
            )
        )

    return results


def _load_batches_and_consumption(
    db: Session,
    as_of_date: date,
    facility_id: int | None = None,
    medicine_id: int | None = None,
) -> tuple[
    dict[tuple[int, int], list[MedicineBatch]],
    dict[tuple[int, int], list[ConsumptionHistory]],
]:
    stmt = (
        select(MedicineBatch)
        .options(joinedload(MedicineBatch.facility), joinedload(MedicineBatch.medicine))
    )
    if facility_id is not None:
        stmt = stmt.where(MedicineBatch.facility_id == facility_id)
    if medicine_id is not None:
        stmt = stmt.where(MedicineBatch.medicine_id == medicine_id)

    batches = list(db.scalars(stmt).all())
    if not batches:
        return {}, {}

    batches_by_key: dict[tuple[int, int], list[MedicineBatch]] = defaultdict(list)
    fac_ids: set[int] = set()
    med_ids: set[int] = set()
    for batch in batches:
        batches_by_key[(batch.facility_id, batch.medicine_id)].append(batch)
        fac_ids.add(batch.facility_id)
        med_ids.add(batch.medicine_id)

    cutoff_90d = as_of_date - timedelta(days=90)
    consumption_by_key: dict[tuple[int, int], list[ConsumptionHistory]] = defaultdict(list)
    for row in db.scalars(
        select(ConsumptionHistory).where(
            ConsumptionHistory.facility_id.in_(fac_ids),
            ConsumptionHistory.medicine_id.in_(med_ids),
            ConsumptionHistory.date >= cutoff_90d,
            ConsumptionHistory.date <= as_of_date,
        )
    ).all():
        consumption_by_key[(row.facility_id, row.medicine_id)].append(row)

    return batches_by_key, consumption_by_key


def _matches_expiry_window(item: BatchExpiryAnalysisResponse, window_filter: str) -> bool:
    val = window_filter.strip().lower()
    if val in {"expired", "0"}:
        return item.is_expired
    if val in {"7", "7d", "within_7d"}:
        return not item.is_expired and item.days_until_expiry <= 7
    if val in {"15", "15d", "within_15d"}:
        return not item.is_expired and item.days_until_expiry <= 15
    if val in {"30", "30d", "within_30d"}:
        return not item.is_expired and item.days_until_expiry <= 30
    if val in {"60", "60d", "within_60d"}:
        return not item.is_expired and item.days_until_expiry <= 60
    if val in {"beyond_60d", ">60d"}:
        return not item.is_expired and item.days_until_expiry > 60
    return True


def generate_expiry_analysis(
    db: Session,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    expiry_window: str | None = None,
    risk_category: str | None = None,
    search: str | None = None,
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> list[BatchExpiryAnalysisResponse]:
    """Analyze all matching medicine batches for expiry risk, FEFO order, and wastage."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()

    batches_by_key, consumption_by_key = _load_batches_and_consumption(
        db=db, as_of_date=ref_date, facility_id=facility_id, medicine_id=medicine_id
    )

    normalized_risk = risk_category.upper().strip() if risk_category else None
    search_lower = search.strip().lower() if search else None

    all_items: list[BatchExpiryAnalysisResponse] = []
    for key, group_batches in batches_by_key.items():
        evaluated = evaluate_facility_medicine_batches(
            batches=group_batches,
            consumption_records=consumption_by_key.get(key, []),
            as_of_date=ref_date,
            settings=cfg,
        )
        all_items.extend(evaluated)

    filtered: list[BatchExpiryAnalysisResponse] = []
    for item in all_items:
        if normalized_risk and item.risk_category != normalized_risk:
            continue
        if expiry_window and not _matches_expiry_window(item, expiry_window):
            continue
        if search_lower:
            haystack = (
                f"{item.batch_number} {item.facility_code} {item.facility_name} "
                f"{item.medicine_sku} {item.medicine_name} {item.medicine_category}"
            ).lower()
            if search_lower not in haystack:
                continue
        filtered.append(item)

    filtered.sort(
        key=lambda x: (
            EXPIRY_RISK_ORDER[x.risk_category],
            x.days_until_expiry,
            -x.potential_wastage,
            x.facility_code,
            x.medicine_sku,
        )
    )
    return filtered


def generate_expiry_detail(
    db: Session,
    batch_id: int,
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> BatchExpiryDetailResponse | None:
    """Return batch expiry analysis plus full facility FEFO sibling queue."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()

    target = db.scalar(
        select(MedicineBatch)
        .where(MedicineBatch.id == batch_id)
        .options(joinedload(MedicineBatch.facility), joinedload(MedicineBatch.medicine))
    )
    if not target:
        return None

    batches_by_key, consumption_by_key = _load_batches_and_consumption(
        db=db,
        as_of_date=ref_date,
        facility_id=target.facility_id,
        medicine_id=target.medicine_id,
    )
    key = (target.facility_id, target.medicine_id)
    evaluated = evaluate_facility_medicine_batches(
        batches=batches_by_key.get(key, []),
        consumption_records=consumption_by_key.get(key, []),
        as_of_date=ref_date,
        settings=cfg,
    )

    target_item = next((item for item in evaluated if item.batch_id == batch_id), None)
    if not target_item:
        return None

    # Order FEFO queue: usable batches by fefo_priority ascending, then non-usable
    sorted_siblings = sorted(
        evaluated,
        key=lambda s: (
            0 if s.fefo_priority is not None else 1,
            s.fefo_priority if s.fefo_priority is not None else 9999,
            s.expiry_date,
        ),
    )

    fefo_queue = [
        FacilityFefoSibling(
            batch_id=s.batch_id,
            batch_number=s.batch_number,
            expiry_date=s.expiry_date,
            days_until_expiry=s.days_until_expiry,
            batch_status=s.batch_status,
            is_usable=s.is_usable,
            batch_quantity=s.batch_quantity,
            usable_quantity=s.usable_quantity,
            fefo_priority=s.fefo_priority,
            estimated_consumed_before_expiry=s.estimated_consumed_before_expiry,
            potential_wastage=s.potential_wastage,
            risk_category=s.risk_category,
        )
        for s in sorted_siblings
    ]

    return BatchExpiryDetailResponse(
        **target_item.model_dump(),
        fefo_queue=fefo_queue,
    )


def generate_expiry_summary(
    db: Session,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    as_of_date: date | None = None,
    settings: Settings | None = None,
) -> ExpirySummaryResponse:
    """Aggregate expiry window metrics, risk counts, and estimated wastage."""
    cfg = settings or get_settings()
    ref_date = as_of_date or date.today()

    items = generate_expiry_analysis(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
        as_of_date=ref_date,
        settings=cfg,
    )

    window_buckets: dict[ExpiryWindowBucket, list[BatchExpiryAnalysisResponse]] = defaultdict(list)
    for item in items:
        window_buckets[item.expiry_window].append(item)

    window_breakdown = [
        ExpiryWindowMetric(
            window_key=key,
            label=label,
            batch_count=len(window_buckets[key]),
            total_units=sum(i.batch_quantity for i in window_buckets[key]),
            usable_units=sum(i.usable_quantity for i in window_buckets[key]),
            potential_wastage_units=round(
                sum(i.potential_wastage for i in window_buckets[key]), 2
            ),
            potential_wastage_value=round(
                sum(i.potential_wastage_value for i in window_buckets[key]), 2
            ),
        )
        for key, label in WINDOW_DEFINITIONS
    ]

    top_wastage = sorted(
        [i for i in items if i.potential_wastage > 0 or i.is_expired],
        key=lambda i: (-i.potential_wastage_value, -i.potential_wastage, i.days_until_expiry),
    )[:8]

    return ExpirySummaryResponse(
        as_of_date=ref_date,
        total_batches=len(items),
        usable_batches_count=sum(1 for i in items if i.is_usable),
        expired_batches_count=sum(1 for i in items if i.is_expired),
        quarantined_batches_count=sum(1 for i in items if i.is_quarantined),
        within_7d_count=sum(1 for i in items if not i.is_expired and i.days_until_expiry <= 7),
        within_15d_count=sum(1 for i in items if not i.is_expired and i.days_until_expiry <= 15),
        within_30d_count=sum(1 for i in items if not i.is_expired and i.days_until_expiry <= 30),
        within_60d_count=sum(1 for i in items if not i.is_expired and i.days_until_expiry <= 60),
        expired_risk_count=sum(1 for i in items if i.risk_category == "EXPIRED"),
        critical_count=sum(1 for i in items if i.risk_category == "CRITICAL"),
        high_count=sum(1 for i in items if i.risk_category == "HIGH"),
        medium_count=sum(1 for i in items if i.risk_category == "MEDIUM"),
        low_count=sum(1 for i in items if i.risk_category == "LOW"),
        total_usable_units=sum(i.usable_quantity for i in items),
        total_excluded_units=sum(i.excluded_quantity for i in items),
        total_estimated_wastage_units=round(sum(i.potential_wastage for i in items), 2),
        total_estimated_wastage_value=round(sum(i.potential_wastage_value for i in items), 2),
        window_breakdown=window_breakdown,
        top_wastage_batches=top_wastage,
    )
