"""API endpoints for Intelligent Procurement Suggestions."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.procurement import (
    ApproveProcurementRequest,
    GenerateProcurementResponse,
    ProcurementPriority,
    ProcurementStatus,
    ProcurementSuggestionResponse,
    ProcurementSummaryResponse,
    RejectProcurementRequest,
)
from app.services.procurement_engine import (
    approve_procurement_suggestion,
    generate_procurement_suggestions,
    get_procurement_suggestion,
    get_procurement_summary,
    list_procurement_suggestions,
    reject_procurement_suggestion,
)

router = APIRouter(prefix="/procurement", tags=["Procurement"])


@router.get("", response_model=list[ProcurementSuggestionResponse])
def get_procurement_suggestions(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    status: ProcurementStatus | None = Query(default=None),
    priority: ProcurementPriority | None = Query(default=None),
    risk: str | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[ProcurementSuggestionResponse]:
    """List procurement suggestions with facility, medicine, priority, and status filters."""
    return list_procurement_suggestions(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
        suggestion_status=status,
        priority=priority,
        risk=risk,
        search=search,
    )


@router.get("/summary", response_model=ProcurementSummaryResponse)
def get_procurement_overview(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ProcurementSummaryResponse:
    """Return aggregate procurement counts, simulated costs, and assumptions."""
    return get_procurement_summary(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
    )


@router.get("/{suggestion_id}", response_model=ProcurementSuggestionResponse)
def get_procurement_detail(
    suggestion_id: int,
    db: Session = Depends(get_db),
) -> ProcurementSuggestionResponse:
    """Fetch a single procurement suggestion by ID."""
    return get_procurement_suggestion(db=db, suggestion_id=suggestion_id)


@router.post("/generate", response_model=GenerateProcurementResponse)
def generate_procurement(
    db: Session = Depends(get_db),
) -> GenerateProcurementResponse:
    """Generate simulated procurement suggestions without modifying inventory or creating POs."""
    return generate_procurement_suggestions(db=db)


@router.post("/{suggestion_id}/approve", response_model=ProcurementSuggestionResponse)
def approve_procurement(
    suggestion_id: int,
    payload: ApproveProcurementRequest | None = None,
    db: Session = Depends(get_db),
) -> ProcurementSuggestionResponse:
    """Approve a PENDING procurement suggestion (simulated planning only; no external PO)."""
    body = payload or ApproveProcurementRequest()
    return approve_procurement_suggestion(
        db=db,
        suggestion_id=suggestion_id,
        approved_quantity=body.approved_quantity,
        decision_notes=body.decision_notes,
    )


@router.post("/{suggestion_id}/reject", response_model=ProcurementSuggestionResponse)
def reject_procurement(
    suggestion_id: int,
    payload: RejectProcurementRequest | None = None,
    db: Session = Depends(get_db),
) -> ProcurementSuggestionResponse:
    """Reject a PENDING or APPROVED procurement suggestion."""
    body = payload or RejectProcurementRequest()
    return reject_procurement_suggestion(
        db=db,
        suggestion_id=suggestion_id,
        decision_notes=body.decision_notes,
    )
