"""API endpoints for the medicine catalog."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.db.database import get_db
from app.db.models import Inventory, Medicine
from app.schemas.medicine import (
    MedicineCreate,
    MedicineDetailResponse,
    MedicineFacilityStock,
    MedicineResponse,
)
from app.services.status import classify_stock_status

router = APIRouter(prefix="/medicines", tags=["Medicines"])


@router.get("", response_model=list[MedicineResponse])
def list_medicines(
    category: str | None = Query(default=None),
    is_critical: bool | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[MedicineResponse]:
    """List medicines with optional filtering and network-wide stock totals."""
    stmt = (
        select(Medicine)
        .options(selectinload(Medicine.inventories))
        .order_by(Medicine.sku.asc())
    )
    if category:
        stmt = stmt.where(Medicine.category == category)
    if is_critical is not None:
        stmt = stmt.where(Medicine.is_critical == is_critical)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            (Medicine.name.ilike(pattern))
            | (Medicine.generic_name.ilike(pattern))
            | (Medicine.sku.ilike(pattern))
        )

    medicines = db.scalars(stmt).all()
    return [
        MedicineResponse(
            id=med.id,
            sku=med.sku,
            name=med.name,
            generic_name=med.generic_name,
            category=med.category,
            unit=med.unit,
            storage_temp=med.storage_temp,
            unit_cost=med.unit_cost,
            is_critical=med.is_critical,
            created_at=med.created_at,
            total_network_stock=sum(inv.quantity_on_hand for inv in med.inventories),
            facilities_count=len(med.inventories),
        )
        for med in medicines
    ]


@router.get("/{medicine_id}", response_model=MedicineDetailResponse)
def get_medicine(medicine_id: int, db: Session = Depends(get_db)) -> MedicineDetailResponse:
    """Fetch medicine details and per-facility stock breakdown."""
    stmt = (
        select(Medicine)
        .where(Medicine.id == medicine_id)
        .options(selectinload(Medicine.inventories).selectinload(Inventory.facility))
    )
    med = db.scalar(stmt)
    if not med:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found")

    facility_stocks = [
        MedicineFacilityStock(
            facility_id=inv.facility_id,
            facility_code=inv.facility.code,
            facility_name=inv.facility.name,
            quantity_on_hand=inv.quantity_on_hand,
            minimum_stock=inv.minimum_stock,
            safety_stock=inv.safety_stock,
            reorder_point=inv.reorder_point,
            max_capacity=inv.max_capacity,
            stock_status=classify_stock_status(
                inv.quantity_on_hand, inv.safety_stock, inv.minimum_stock
            ),
        )
        for inv in sorted(med.inventories, key=lambda item: item.facility.code)
    ]

    return MedicineDetailResponse(
        id=med.id,
        sku=med.sku,
        name=med.name,
        generic_name=med.generic_name,
        category=med.category,
        unit=med.unit,
        storage_temp=med.storage_temp,
        unit_cost=med.unit_cost,
        is_critical=med.is_critical,
        created_at=med.created_at,
        total_network_stock=sum(inv.quantity_on_hand for inv in med.inventories),
        facilities_count=len(med.inventories),
        facility_stocks=facility_stocks,
    )


@router.post("", response_model=MedicineResponse, status_code=status.HTTP_201_CREATED)
def create_medicine(payload: MedicineCreate, db: Session = Depends(get_db)) -> MedicineResponse:
    """Add a new medicine to the catalog."""
    med = Medicine(**payload.model_dump())
    db.add(med)
    try:
        db.commit()
        db.refresh(med)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Medicine with this SKU or name already exists",
        ) from exc

    return MedicineResponse(
        id=med.id,
        sku=med.sku,
        name=med.name,
        generic_name=med.generic_name,
        category=med.category,
        unit=med.unit,
        storage_temp=med.storage_temp,
        unit_cost=med.unit_cost,
        is_critical=med.is_critical,
        created_at=med.created_at,
    )
