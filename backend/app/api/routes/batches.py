"""API endpoints for medicine batches and expiry tracking."""

from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.db.database import get_db
from app.db.models import HealthcareFacility, Inventory, Medicine, MedicineBatch
from app.schemas.batch import BatchCreate, BatchResponse

router = APIRouter(prefix="/batches", tags=["Batches"])


def _to_batch_response(batch: MedicineBatch, today: date) -> BatchResponse:
    return BatchResponse(
        id=batch.id,
        facility_id=batch.facility_id,
        facility_code=batch.facility.code,
        facility_name=batch.facility.name,
        medicine_id=batch.medicine_id,
        medicine_sku=batch.medicine.sku,
        medicine_name=batch.medicine.name,
        medicine_unit=batch.medicine.unit,
        batch_number=batch.batch_number,
        quantity=batch.quantity,
        manufacture_date=batch.manufacture_date,
        expiry_date=batch.expiry_date,
        days_until_expiry=(batch.expiry_date - today).days,
        supplier_name=batch.supplier_name,
        status=batch.status,
        created_at=batch.created_at,
    )


@router.get("", response_model=list[BatchResponse])
def list_batches(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    batch_status: str | None = Query(default=None, alias="status"),
    expiring_within_days: int | None = Query(default=None, ge=0, le=730),
    db: Session = Depends(get_db),
) -> list[BatchResponse]:
    """List medicine batches ordered by earliest expiry date."""
    today = date.today()
    stmt = (
        select(MedicineBatch)
        .options(joinedload(MedicineBatch.facility), joinedload(MedicineBatch.medicine))
        .order_by(MedicineBatch.expiry_date.asc())
    )
    if facility_id is not None:
        stmt = stmt.where(MedicineBatch.facility_id == facility_id)
    if medicine_id is not None:
        stmt = stmt.where(MedicineBatch.medicine_id == medicine_id)
    if batch_status:
        stmt = stmt.where(MedicineBatch.status == batch_status)
    if expiring_within_days is not None:
        cutoff = today + timedelta(days=expiring_within_days)
        stmt = stmt.where(MedicineBatch.expiry_date <= cutoff)

    batches = db.scalars(stmt).all()
    return [_to_batch_response(batch, today) for batch in batches]


@router.post("", response_model=BatchResponse, status_code=status.HTTP_201_CREATED)
def create_batch(payload: BatchCreate, db: Session = Depends(get_db)) -> BatchResponse:
    """Register a new medicine batch and increment matching facility inventory."""
    facility = db.get(HealthcareFacility, payload.facility_id)
    if not facility:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facility not found")

    medicine = db.get(Medicine, payload.medicine_id)
    if not medicine:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found")

    batch = MedicineBatch(**payload.model_dump())
    db.add(batch)

    inventory = db.scalar(
        select(Inventory).where(
            Inventory.facility_id == payload.facility_id,
            Inventory.medicine_id == payload.medicine_id,
        )
    )
    if inventory and payload.status in {"active", "near_expiry"}:
        inventory.quantity_on_hand += payload.quantity

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Batch number already exists for this facility and medicine",
        ) from exc

    db.refresh(batch)
    batch.facility = facility
    batch.medicine = medicine
    return _to_batch_response(batch, date.today())
