"""API endpoints for Smart Medicine Redistribution workflow."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.redistribution import (
    ApproveProposalRequest,
    CompleteProposalRequest,
    GenerateRedistributionResponse,
    RedistributionSummaryResponse,
    RejectProposalRequest,
    TransferProposalResponse,
    TransferStatus,
)
from app.services.redistribution_engine import (
    approve_proposal,
    complete_proposal,
    generate_redistribution_proposals,
    get_proposal,
    get_redistribution_summary,
    list_proposals,
    reject_proposal,
)

router = APIRouter(prefix="/redistribution", tags=["Redistribution"])


@router.get("", response_model=list[TransferProposalResponse])
def get_redistribution_proposals(
    facility_id: int | None = Query(default=None, description="Matches either donor or receiver facility"),
    donor_facility_id: int | None = Query(default=None),
    receiver_facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    status: TransferStatus | None = Query(default=None),
    risk: str | None = Query(default=None, description="Filter by receiver risk before transfer"),
    risk_category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[TransferProposalResponse]:
    """List redistribution transfer proposals with optional filters."""
    return list_proposals(
        db=db,
        facility_id=facility_id,
        donor_facility_id=donor_facility_id,
        receiver_facility_id=receiver_facility_id,
        medicine_id=medicine_id,
        proposal_status=status,
        risk_category=risk or risk_category,
        search=search,
    )


@router.get("/summary", response_model=RedistributionSummaryResponse)
def get_redistribution_overview(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> RedistributionSummaryResponse:
    """Return summary metrics, unmet shortages, simulated logistics config, and transfer history."""
    return get_redistribution_summary(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
    )


@router.get("/{proposal_id}", response_model=TransferProposalResponse)
def get_redistribution_proposal_detail(
    proposal_id: int,
    db: Session = Depends(get_db),
) -> TransferProposalResponse:
    """Get a single redistribution proposal by ID."""
    return get_proposal(db=db, proposal_id=proposal_id)


@router.post("/generate", response_model=GenerateRedistributionResponse)
def generate_recommendations(
    db: Session = Depends(get_db),
) -> GenerateRedistributionResponse:
    """Run the Smart Redistribution engine and store PENDING proposals without modifying stock."""
    return generate_redistribution_proposals(db=db)


@router.post("/{proposal_id}/approve", response_model=TransferProposalResponse)
def approve_redistribution_proposal(
    proposal_id: int,
    payload: ApproveProposalRequest | None = None,
    db: Session = Depends(get_db),
) -> TransferProposalResponse:
    """Approve a PENDING transfer proposal (does not deduct inventory)."""
    body = payload or ApproveProposalRequest()
    return approve_proposal(
        db=db,
        proposal_id=proposal_id,
        approved_quantity=body.approved_quantity,
        decision_notes=body.decision_notes,
    )


@router.post("/{proposal_id}/reject", response_model=TransferProposalResponse)
def reject_redistribution_proposal(
    proposal_id: int,
    payload: RejectProposalRequest | None = None,
    db: Session = Depends(get_db),
) -> TransferProposalResponse:
    """Reject a PENDING or APPROVED transfer proposal (does not modify inventory)."""
    body = payload or RejectProposalRequest()
    return reject_proposal(
        db=db,
        proposal_id=proposal_id,
        decision_notes=body.decision_notes,
    )


@router.post("/{proposal_id}/complete", response_model=TransferProposalResponse)
def complete_redistribution_proposal(
    proposal_id: int,
    payload: CompleteProposalRequest | None = None,
    db: Session = Depends(get_db),
) -> TransferProposalResponse:
    """Complete an APPROVED transfer atomically, updating donor and receiver stock."""
    body = payload or CompleteProposalRequest()
    return complete_proposal(
        db=db,
        proposal_id=proposal_id,
        notes=body.notes,
    )
