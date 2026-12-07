"""API endpoints for daily consumption history."""

from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.db.database import get_db
from app.db.models import ConsumptionHistory, HealthcareFacility, Medicine
from app.schemas.consumption import (
    ConsumptionCreate,
    ConsumptionHistoryResponse,
    ConsumptionRecordResponse,
    ConsumptionSummaryStats,
)

router = APIRouter(prefix="/consumption", tags=["Consumption History"])


@router.get("", response_model=ConsumptionHistoryResponse)
def list_consumption_history(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    days: int = Query(default=90, ge=1, le=365),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ConsumptionHistoryResponse:
    """Query daily medicine consumption history with descriptive summary metrics."""
    effective_end = end_date or date.today()
    effective_start = start_date or (effective_end - timedelta(days=days - 1))

    stmt = (
        select(ConsumptionHistory)
        .options(
            joinedload(ConsumptionHistory.facility),
            joinedload(ConsumptionHistory.medicine),
        )
        .where(
            ConsumptionHistory.date >= effective_start,
            ConsumptionHistory.date <= effective_end,
        )
        .order_by(ConsumptionHistory.date.asc(), ConsumptionHistory.facility_id.asc())
    )
    if facility_id is not None:
        stmt = stmt.where(ConsumptionHistory.facility_id == facility_id)
    if medicine_id is not None:
        stmt = stmt.where(ConsumptionHistory.medicine_id == medicine_id)

    rows = db.scalars(stmt).all()
    quantities = [r.quantity_consumed for r in rows]
    total_consumed = sum(quantities)
    avg_daily = round(total_consumed / len(quantities), 2) if quantities else 0.0

    summary = ConsumptionSummaryStats(
        days_count=len({r.date for r in rows}),
        total_consumed=total_consumed,
        average_daily=avg_daily,
        min_daily=min(quantities) if quantities else 0,
        max_daily=max(quantities) if quantities else 0,
    )

    records = [
        ConsumptionRecordResponse(
            id=r.id,
            facility_id=r.facility_id,
            facility_code=r.facility.code,
            facility_name=r.facility.name,
            medicine_id=r.medicine_id,
            medicine_sku=r.medicine.sku,
            medicine_name=r.medicine.name,
            medicine_unit=r.medicine.unit,
            date=r.date,
            quantity_consumed=r.quantity_consumed,
            patient_admissions=r.patient_admissions,
            notes=r.notes,
        )
        for r in rows
    ]

    return ConsumptionHistoryResponse(summary=summary, records=records)


@router.post("", response_model=ConsumptionRecordResponse, status_code=status.HTTP_201_CREATED)
def create_consumption_record(
    payload: ConsumptionCreate,
    db: Session = Depends(get_db),
) -> ConsumptionRecordResponse:
    """Log a daily medicine consumption record."""
    facility = db.get(HealthcareFacility, payload.facility_id)
    if not facility:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facility not found")

    medicine = db.get(Medicine, payload.medicine_id)
    if not medicine:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found")

    record = ConsumptionHistory(**payload.model_dump())
    db.add(record)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Consumption record already exists for this facility, medicine, and date",
        ) from exc

    db.refresh(record)
    return ConsumptionRecordResponse(
        id=record.id,
        facility_id=record.facility_id,
        facility_code=facility.code,
        facility_name=facility.name,
        medicine_id=record.medicine_id,
        medicine_sku=medicine.sku,
        medicine_name=medicine.name,
        medicine_unit=medicine.unit,
        date=record.date,
        quantity_consumed=record.quantity_consumed,
        patient_admissions=record.patient_admissions,
        notes=record.notes,
    )
