"""API endpoints for medicine expiry monitoring, FEFO prioritization, and wastage prediction."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.expiry import (
    BatchExpiryAnalysisResponse,
    BatchExpiryDetailResponse,
    ExpiryRiskCategory,
    ExpirySummaryResponse,
)
from app.services.expiry_engine import (
    generate_expiry_analysis,
    generate_expiry_detail,
    generate_expiry_summary,
)

router = APIRouter(prefix="/expiry", tags=["Expiry Intelligence"])


@router.get("", response_model=list[BatchExpiryAnalysisResponse])
def list_expiry_batches(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    expiry_window: str | None = Query(
        default=None,
        description="Filter by window: expired, 7, 15, 30, 60, or beyond_60d",
    ),
    risk: ExpiryRiskCategory | None = Query(default=None),
    risk_category: ExpiryRiskCategory | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[BatchExpiryAnalysisResponse]:
    """List analyzed batches with expiry windows, FEFO priority, wastage, and risk levels."""
    effective_risk = risk or risk_category
    return generate_expiry_analysis(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
        expiry_window=expiry_window,
        risk_category=effective_risk,
        search=search,
    )


@router.get("/summary", response_model=ExpirySummaryResponse)
def get_expiry_summary(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ExpirySummaryResponse:
    """Return aggregate expiry window metrics, risk counts, and estimated wastage summary."""
    return generate_expiry_summary(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
    )


@router.get("/{batch_id}", response_model=BatchExpiryDetailResponse)
def get_expiry_batch_detail(
    batch_id: int,
    db: Session = Depends(get_db),
) -> BatchExpiryDetailResponse:
    """Return batch expiry analysis along with the facility FEFO sibling queue."""
    detail = generate_expiry_detail(db=db, batch_id=batch_id)
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Medicine batch not found",
        )
    return detail
