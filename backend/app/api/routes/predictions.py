"""API endpoints for predictive medicine stockout intelligence."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.prediction import (
    PredictionSummaryResponse,
    RiskCategory,
    StockoutPredictionDetailResponse,
    StockoutPredictionResponse,
)
from app.services.stockout_engine import (
    generate_prediction_detail,
    generate_prediction_summary,
    generate_predictions,
)

router = APIRouter(prefix="/predictions", tags=["Predictions"])


@router.get("", response_model=list[StockoutPredictionResponse])
def list_stockout_predictions(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    risk: RiskCategory | None = Query(default=None, description="Filter by risk category"),
    risk_category: RiskCategory | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[StockoutPredictionResponse]:
    """Evaluate stockout predictions across facilities and medicines."""
    effective_risk = risk or risk_category
    return generate_predictions(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
        risk_category=effective_risk,
        search=search,
    )


@router.get("/summary", response_model=PredictionSummaryResponse)
def get_predictions_summary(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> PredictionSummaryResponse:
    """Return aggregate risk counts, threshold settings, and top urgent stockout risks."""
    return generate_prediction_summary(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
    )


@router.get("/{inventory_id}", response_model=StockoutPredictionDetailResponse)
def get_prediction_detail(
    inventory_id: int,
    db: Session = Depends(get_db),
) -> StockoutPredictionDetailResponse:
    """Return detailed stockout forecast, 90-day consumption history, and 30-day projection."""
    detail = generate_prediction_detail(db=db, inventory_id=inventory_id)
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Inventory record not found for prediction",
        )
    return detail
