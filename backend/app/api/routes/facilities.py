"""API endpoints for healthcare facilities."""

from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.db.database import get_db
from app.db.models import HealthcareFacility
from app.schemas.facility import FacilityCreate, FacilitySummary
from app.services.status import classify_stock_status

router = APIRouter(prefix="/facilities", tags=["Facilities"])


def _to_facility_summary(facility: HealthcareFacility, today: date) -> FacilitySummary:
    """Compute live summary counts from loaded facility relationships."""
    near_expiry_cutoff = today + timedelta(days=30)
    critical_count = 0
    low_count = 0
    total_units = 0

    for inv in facility.inventories:
        total_units += inv.quantity_on_hand
        stock_status = classify_stock_status(
            inv.quantity_on_hand, inv.safety_stock, inv.minimum_stock
        )
        if stock_status == "critical":
            critical_count += 1
        elif stock_status == "low":
            low_count += 1

    near_expiry_count = sum(
        1
        for batch in facility.batches
        if batch.quantity > 0
        and batch.status in {"active", "near_expiry"}
        and batch.expiry_date <= near_expiry_cutoff
    )

    incoming_count = sum(
        1
        for shipment in facility.incoming_shipments
        if shipment.status in {"ordered", "in_transit", "delayed"}
    )

    return FacilitySummary(
        id=facility.id,
        code=facility.code,
        name=facility.name,
        facility_type=facility.facility_type,
        city=facility.city,
        region=facility.region,
        bed_capacity=facility.bed_capacity,
        latitude=facility.latitude,
        longitude=facility.longitude,
        contact_email=facility.contact_email,
        created_at=facility.created_at,
        total_skus=len(facility.inventories),
        total_units=total_units,
        critical_stock_count=critical_count,
        low_stock_count=low_count,
        near_expiry_batches_count=near_expiry_count,
        incoming_shipments_count=incoming_count,
    )


@router.get("", response_model=list[FacilitySummary])
def list_facilities(db: Session = Depends(get_db)) -> list[FacilitySummary]:
    """List all healthcare facilities with inventory and shipment summary counts."""
    stmt = (
        select(HealthcareFacility)
        .options(
            selectinload(HealthcareFacility.inventories),
            selectinload(HealthcareFacility.batches),
            selectinload(HealthcareFacility.incoming_shipments),
        )
        .order_by(HealthcareFacility.code.asc())
    )
    facilities = db.scalars(stmt).all()
    today = date.today()
    return [_to_facility_summary(fac, today) for fac in facilities]


@router.get("/{facility_id}", response_model=FacilitySummary)
def get_facility(facility_id: int, db: Session = Depends(get_db)) -> FacilitySummary:
    """Fetch a single healthcare facility by ID with summary counts."""
    stmt = (
        select(HealthcareFacility)
        .where(HealthcareFacility.id == facility_id)
        .options(
            selectinload(HealthcareFacility.inventories),
            selectinload(HealthcareFacility.batches),
            selectinload(HealthcareFacility.incoming_shipments),
        )
    )
    facility = db.scalar(stmt)
    if not facility:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facility not found")
    return _to_facility_summary(facility, date.today())


@router.post("", response_model=FacilitySummary, status_code=status.HTTP_201_CREATED)
def create_facility(payload: FacilityCreate, db: Session = Depends(get_db)) -> FacilitySummary:
    """Create a new healthcare facility."""
    facility = HealthcareFacility(**payload.model_dump())
    db.add(facility)
    try:
        db.commit()
        db.refresh(facility)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Facility with this code or name already exists",
        ) from exc

    return FacilitySummary(
        id=facility.id,
        code=facility.code,
        name=facility.name,
        facility_type=facility.facility_type,
        city=facility.city,
        region=facility.region,
        bed_capacity=facility.bed_capacity,
        latitude=facility.latitude,
        longitude=facility.longitude,
        contact_email=facility.contact_email,
        created_at=facility.created_at,
    )
