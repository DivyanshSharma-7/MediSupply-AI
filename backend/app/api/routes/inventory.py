"""API endpoints for facility inventory levels and incoming shipments."""

from datetime import date, datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db.database import get_db
from app.db.models import (
    HealthcareFacility,
    IncomingShipment,
    Inventory,
    Medicine,
    MedicineBatch,
)
from app.schemas.inventory import (
    IncomingShipmentResponse,
    InventoryResponse,
    InventoryUpdate,
)
from app.services.status import classify_stock_status

router = APIRouter(prefix="/inventory", tags=["Inventory"])


def _build_inventory_response(
    inv: Inventory,
    near_expiry_qty: int,
    incoming_qty: int,
) -> InventoryResponse:
    return InventoryResponse(
        id=inv.id,
        facility_id=inv.facility_id,
        facility_code=inv.facility.code,
        facility_name=inv.facility.name,
        medicine_id=inv.medicine_id,
        medicine_sku=inv.medicine.sku,
        medicine_name=inv.medicine.name,
        medicine_category=inv.medicine.category,
        medicine_unit=inv.medicine.unit,
        is_critical=inv.medicine.is_critical,
        quantity_on_hand=inv.quantity_on_hand,
        minimum_stock=inv.minimum_stock,
        safety_stock=inv.safety_stock,
        reorder_point=inv.reorder_point,
        max_capacity=inv.max_capacity,
        stock_status=classify_stock_status(
            inv.quantity_on_hand, inv.safety_stock, inv.minimum_stock
        ),
        near_expiry_quantity=near_expiry_qty,
        incoming_quantity=incoming_qty,
        last_updated=inv.last_updated,
    )


@router.get("/shipments", response_model=list[IncomingShipmentResponse])
def list_incoming_shipments(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    shipment_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> list[IncomingShipmentResponse]:
    """List incoming shipments across facilities."""
    stmt = (
        select(IncomingShipment)
        .options(
            joinedload(IncomingShipment.facility),
            joinedload(IncomingShipment.medicine),
        )
        .order_by(IncomingShipment.expected_delivery_date.asc())
    )
    if facility_id is not None:
        stmt = stmt.where(IncomingShipment.facility_id == facility_id)
    if medicine_id is not None:
        stmt = stmt.where(IncomingShipment.medicine_id == medicine_id)
    if shipment_status:
        stmt = stmt.where(IncomingShipment.status == shipment_status)

    shipments = db.scalars(stmt).all()
    return [
        IncomingShipmentResponse(
            id=s.id,
            facility_id=s.facility_id,
            facility_code=s.facility.code,
            facility_name=s.facility.name,
            medicine_id=s.medicine_id,
            medicine_sku=s.medicine.sku,
            medicine_name=s.medicine.name,
            medicine_unit=s.medicine.unit,
            purchase_order_number=s.purchase_order_number,
            supplier_name=s.supplier_name,
            quantity=s.quantity,
            order_date=s.order_date,
            expected_delivery_date=s.expected_delivery_date,
            actual_delivery_date=s.actual_delivery_date,
            status=s.status,
        )
        for s in shipments
    ]


@router.get("", response_model=list[InventoryResponse])
def list_inventory(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    category: str | None = Query(default=None),
    stock_status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[InventoryResponse]:
    """List inventory levels with threshold classifications, near-expiry, and incoming totals."""
    stmt = (
        select(Inventory)
        .join(Inventory.facility)
        .join(Inventory.medicine)
        .options(joinedload(Inventory.facility), joinedload(Inventory.medicine))
        .order_by(HealthcareFacility.code.asc(), Medicine.sku.asc())
    )
    if facility_id is not None:
        stmt = stmt.where(Inventory.facility_id == facility_id)
    if medicine_id is not None:
        stmt = stmt.where(Inventory.medicine_id == medicine_id)
    if category:
        stmt = stmt.where(Medicine.category == category)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            (Medicine.name.ilike(pattern))
            | (Medicine.sku.ilike(pattern))
            | (HealthcareFacility.name.ilike(pattern))
            | (HealthcareFacility.code.ilike(pattern))
        )

    inventories = db.scalars(stmt).all()

    near_expiry_cutoff = date.today() + timedelta(days=30)
    batch_rows = db.scalars(
        select(MedicineBatch).where(
            MedicineBatch.quantity > 0,
            MedicineBatch.status.in_(["active", "near_expiry"]),
            MedicineBatch.expiry_date <= near_expiry_cutoff,
        )
    ).all()
    near_expiry_map: dict[tuple[int, int], int] = {}
    for batch in batch_rows:
        key = (batch.facility_id, batch.medicine_id)
        near_expiry_map[key] = near_expiry_map.get(key, 0) + batch.quantity

    shipment_rows = db.scalars(
        select(IncomingShipment).where(
            IncomingShipment.status.in_(["ordered", "in_transit", "delayed"])
        )
    ).all()
    incoming_map: dict[tuple[int, int], int] = {}
    for shipment in shipment_rows:
        key = (shipment.facility_id, shipment.medicine_id)
        incoming_map[key] = incoming_map.get(key, 0) + shipment.quantity

    results: list[InventoryResponse] = []
    for inv in inventories:
        key = (inv.facility_id, inv.medicine_id)
        item = _build_inventory_response(
            inv=inv,
            near_expiry_qty=near_expiry_map.get(key, 0),
            incoming_qty=incoming_map.get(key, 0),
        )
        if stock_status and item.stock_status != stock_status:
            continue
        results.append(item)

    return results


@router.get("/{inventory_id}", response_model=InventoryResponse)
def get_inventory_item(inventory_id: int, db: Session = Depends(get_db)) -> InventoryResponse:
    """Get a single inventory record by ID."""
    inv = db.scalar(
        select(Inventory)
        .where(Inventory.id == inventory_id)
        .options(joinedload(Inventory.facility), joinedload(Inventory.medicine))
    )
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory record not found")

    near_expiry_cutoff = date.today() + timedelta(days=30)
    near_expiry_qty = sum(
        b.quantity
        for b in db.scalars(
            select(MedicineBatch).where(
                MedicineBatch.facility_id == inv.facility_id,
                MedicineBatch.medicine_id == inv.medicine_id,
                MedicineBatch.quantity > 0,
                MedicineBatch.expiry_date <= near_expiry_cutoff,
            )
        ).all()
    )
    incoming_qty = sum(
        s.quantity
        for s in db.scalars(
            select(IncomingShipment).where(
                IncomingShipment.facility_id == inv.facility_id,
                IncomingShipment.medicine_id == inv.medicine_id,
                IncomingShipment.status.in_(["ordered", "in_transit", "delayed"]),
            )
        ).all()
    )
    return _build_inventory_response(inv, near_expiry_qty, incoming_qty)


@router.patch("/{inventory_id}", response_model=InventoryResponse)
def update_inventory_item(
    inventory_id: int,
    payload: InventoryUpdate,
    db: Session = Depends(get_db),
) -> InventoryResponse:
    """Update stock level or threshold configuration for an inventory record."""
    inv = db.scalar(
        select(Inventory)
        .where(Inventory.id == inventory_id)
        .options(joinedload(Inventory.facility), joinedload(Inventory.medicine))
    )
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory record not found")

    updates = payload.model_dump(exclude_unset=True)
    new_safety = updates.get("safety_stock", inv.safety_stock)
    new_min = updates.get("minimum_stock", inv.minimum_stock)
    new_max = updates.get("max_capacity", inv.max_capacity)

    if new_safety > new_min:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="safety_stock cannot exceed minimum_stock",
        )
    if new_min > new_max:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="minimum_stock cannot exceed max_capacity",
        )

    for field, value in updates.items():
        setattr(inv, field, value)
    inv.last_updated = datetime.now(timezone.utc)

    db.commit()
    db.refresh(inv)
    return _build_inventory_response(inv, 0, 0)
