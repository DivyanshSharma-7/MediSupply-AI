"""SQLAlchemy ORM models for MediSupply AI."""

from datetime import date, datetime, timezone
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.database import Base


class SystemMetadata(Base):
    """Tracks platform initialization and schema readiness."""

    __tablename__ = "system_metadata"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class HealthcareFacility(Base):
    """Represents a hospital, regional hub, or clinic in the supply network."""

    __tablename__ = "healthcare_facilities"
    __table_args__ = (
        CheckConstraint("bed_capacity > 0", name="ck_facility_bed_capacity_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    facility_type: Mapped[str] = mapped_column(String(64), nullable=False)
    city: Mapped[str] = mapped_column(String(64), nullable=False)
    region: Mapped[str] = mapped_column(String(64), nullable=False)
    bed_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    inventories: Mapped[list["Inventory"]] = relationship(
        back_populates="facility", cascade="all, delete-orphan"
    )
    batches: Mapped[list["MedicineBatch"]] = relationship(
        back_populates="facility", cascade="all, delete-orphan"
    )
    consumption_history: Mapped[list["ConsumptionHistory"]] = relationship(
        back_populates="facility", cascade="all, delete-orphan"
    )
    incoming_shipments: Mapped[list["IncomingShipment"]] = relationship(
        back_populates="facility", cascade="all, delete-orphan"
    )
    outgoing_transfers: Mapped[list["TransferProposal"]] = relationship(
        foreign_keys="TransferProposal.source_facility_id",
        back_populates="source_facility",
        cascade="all, delete-orphan",
    )
    incoming_transfers: Mapped[list["TransferProposal"]] = relationship(
        foreign_keys="TransferProposal.target_facility_id",
        back_populates="target_facility",
        cascade="all, delete-orphan",
    )

    @validates("bed_capacity")
    def _validate_bed_capacity(self, _key: str, value: int) -> int:
        if value is None or value <= 0:
            raise ValueError("bed_capacity must be greater than 0")
        return value


class Medicine(Base):
    """Master catalog of medicines tracked across healthcare facilities."""

    __tablename__ = "medicines"
    __table_args__ = (
        CheckConstraint("unit_cost >= 0", name="ck_medicine_unit_cost_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    generic_name: Mapped[str] = mapped_column(String(128), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_temp: Mapped[str] = mapped_column(String(48), nullable=False, default="15-25°C Ambient")
    unit_cost: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    is_critical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    inventories: Mapped[list["Inventory"]] = relationship(
        back_populates="medicine", cascade="all, delete-orphan"
    )
    batches: Mapped[list["MedicineBatch"]] = relationship(
        back_populates="medicine", cascade="all, delete-orphan"
    )
    consumption_history: Mapped[list["ConsumptionHistory"]] = relationship(
        back_populates="medicine", cascade="all, delete-orphan"
    )
    incoming_shipments: Mapped[list["IncomingShipment"]] = relationship(
        back_populates="medicine", cascade="all, delete-orphan"
    )
    transfer_proposals: Mapped[list["TransferProposal"]] = relationship(
        back_populates="medicine", cascade="all, delete-orphan"
    )

    @validates("unit_cost")
    def _validate_unit_cost(self, _key: str, value: float) -> float:
        if value is None or value < 0:
            raise ValueError("unit_cost cannot be negative")
        return value


class Inventory(Base):
    """Current inventory levels and threshold configuration per facility and medicine."""

    __tablename__ = "inventories"
    __table_args__ = (
        UniqueConstraint("facility_id", "medicine_id", name="uq_inventory_facility_medicine"),
        CheckConstraint("quantity_on_hand >= 0", name="ck_inventory_qty_non_negative"),
        CheckConstraint("minimum_stock >= 0", name="ck_inventory_min_non_negative"),
        CheckConstraint("safety_stock >= 0", name="ck_inventory_safety_non_negative"),
        CheckConstraint("reorder_point >= 0", name="ck_inventory_reorder_non_negative"),
        CheckConstraint("max_capacity > 0", name="ck_inventory_max_capacity_positive"),
        CheckConstraint("safety_stock <= minimum_stock", name="ck_inventory_safety_lte_min"),
        CheckConstraint("minimum_stock <= max_capacity", name="ck_inventory_min_lte_max"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("healthcare_facilities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantity_on_hand: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    minimum_stock: Mapped[int] = mapped_column(Integer, nullable=False)
    safety_stock: Mapped[int] = mapped_column(Integer, nullable=False)
    reorder_point: Mapped[int] = mapped_column(Integer, nullable=False)
    max_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    facility: Mapped["HealthcareFacility"] = relationship(back_populates="inventories")
    medicine: Mapped["Medicine"] = relationship(back_populates="inventories")

    @validates("quantity_on_hand", "minimum_stock", "safety_stock", "reorder_point")
    def _validate_non_negative(self, key: str, value: int) -> int:
        if value is None or value < 0:
            raise ValueError(f"{key} cannot be negative")
        return value

    @validates("max_capacity")
    def _validate_max_capacity(self, _key: str, value: int) -> int:
        if value is None or value <= 0:
            raise ValueError("max_capacity must be greater than 0")
        return value


class MedicineBatch(Base):
    """Lot-level medicine batch tracking with manufacture and expiry dates."""

    __tablename__ = "medicine_batches"
    __table_args__ = (
        UniqueConstraint("facility_id", "medicine_id", "batch_number", name="uq_batch_facility_med_num"),
        CheckConstraint("quantity >= 0", name="ck_batch_qty_non_negative"),
        CheckConstraint("expiry_date > manufacture_date", name="ck_batch_expiry_after_mfg"),
        CheckConstraint(
            "status IN ('active', 'near_expiry', 'expired', 'quarantined', 'depleted')",
            name="ck_batch_valid_status",
        ),
        Index("ix_batch_expiry_date", "expiry_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("healthcare_facilities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_number: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    manufacture_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    supplier_name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    facility: Mapped["HealthcareFacility"] = relationship(back_populates="batches")
    medicine: Mapped["Medicine"] = relationship(back_populates="batches")
    transfer_proposals: Mapped[list["TransferProposal"]] = relationship(back_populates="batch")

    @validates("quantity")
    def _validate_quantity(self, _key: str, value: int) -> int:
        if value is None or value < 0:
            raise ValueError("batch quantity cannot be negative")
        return value

    @validates("status")
    def _validate_status(self, _key: str, value: str) -> str:
        allowed = {"active", "near_expiry", "expired", "quarantined", "depleted"}
        if value not in allowed:
            raise ValueError(f"status must be one of {sorted(allowed)}")
        return value


class ConsumptionHistory(Base):
    """Daily medicine consumption records per facility and medicine."""

    __tablename__ = "consumption_history"
    __table_args__ = (
        UniqueConstraint("facility_id", "medicine_id", "date", name="uq_consumption_facility_med_date"),
        CheckConstraint("quantity_consumed >= 0", name="ck_consumption_qty_non_negative"),
        CheckConstraint(
            "patient_admissions IS NULL OR patient_admissions >= 0",
            name="ck_consumption_admissions_non_negative",
        ),
        Index("ix_consumption_lookup", "facility_id", "medicine_id", "date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("healthcare_facilities.id", ondelete="CASCADE"), nullable=False
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    quantity_consumed: Mapped[int] = mapped_column(Integer, nullable=False)
    patient_admissions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    facility: Mapped["HealthcareFacility"] = relationship(back_populates="consumption_history")
    medicine: Mapped["Medicine"] = relationship(back_populates="consumption_history")

    @validates("quantity_consumed")
    def _validate_qty_consumed(self, _key: str, value: int) -> int:
        if value is None or value < 0:
            raise ValueError("quantity_consumed cannot be negative")
        return value


class IncomingShipment(Base):
    """Scheduled or in-transit medicine deliveries from suppliers."""

    __tablename__ = "incoming_shipments"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_shipment_qty_positive"),
        CheckConstraint(
            "expected_delivery_date >= order_date",
            name="ck_shipment_delivery_after_order",
        ),
        CheckConstraint(
            "status IN ('ordered', 'in_transit', 'delayed', 'delivered', 'cancelled')",
            name="ck_shipment_valid_status",
        ),
        Index("ix_shipment_expected_delivery", "expected_delivery_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("healthcare_facilities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purchase_order_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    supplier_name: Mapped[str] = mapped_column(String(128), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    actual_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="in_transit")

    facility: Mapped["HealthcareFacility"] = relationship(back_populates="incoming_shipments")
    medicine: Mapped["Medicine"] = relationship(back_populates="incoming_shipments")

    @validates("quantity")
    def _validate_quantity(self, _key: str, value: int) -> int:
        if value is None or value <= 0:
            raise ValueError("shipment quantity must be greater than 0")
        return value

    @validates("status")
    def _validate_status(self, _key: str, value: str) -> str:
        allowed = {"ordered", "in_transit", "delayed", "delivered", "cancelled"}
        if value not in allowed:
            raise ValueError(f"status must be one of {sorted(allowed)}")
        return value


class TransferProposal(Base):
    """Inter-facility medicine transfer proposal and approval workflow record."""

    __tablename__ = "transfer_proposals"
    __table_args__ = (
        CheckConstraint("proposed_quantity > 0", name="ck_transfer_qty_positive"),
        CheckConstraint(
            "approved_quantity IS NULL OR approved_quantity > 0",
            name="ck_transfer_approved_qty_positive",
        ),
        CheckConstraint(
            "source_facility_id != target_facility_id",
            name="ck_transfer_distinct_facilities",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'in_transit', 'completed', 'rejected')",
            name="ck_transfer_valid_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("healthcare_facilities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("healthcare_facilities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("medicine_batches.id", ondelete="SET NULL"), nullable=True
    )
    batch_allocations_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    approved_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    estimated_transport_hours: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    priority_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    receiver_risk_before: Mapped[str] = mapped_column(String(32), nullable=False, default="HIGH")
    receiver_risk_after: Mapped[str] = mapped_column(String(32), nullable=False, default="SAFE")
    donor_stock_before: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    donor_stock_after: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    receiver_stock_before: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    receiver_stock_after: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_system_generated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    source_facility: Mapped["HealthcareFacility"] = relationship(
        foreign_keys=[source_facility_id], back_populates="outgoing_transfers"
    )
    target_facility: Mapped["HealthcareFacility"] = relationship(
        foreign_keys=[target_facility_id], back_populates="incoming_transfers"
    )
    medicine: Mapped["Medicine"] = relationship(back_populates="transfer_proposals")
    batch: Mapped["MedicineBatch | None"] = relationship(back_populates="transfer_proposals")
    history_records: Mapped[list["TransferHistory"]] = relationship(
        back_populates="proposal", cascade="all, delete-orphan"
    )

    @validates("proposed_quantity")
    def _validate_quantity(self, _key: str, value: int) -> int:
        if value is None or value <= 0:
            raise ValueError("proposed_quantity must be greater than 0")
        return value

    @validates("approved_quantity")
    def _validate_approved_quantity(self, _key: str, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("approved_quantity must be greater than 0")
        return value

    @validates("status")
    def _validate_status(self, _key: str, value: str) -> str:
        normalized = (value or "").strip().lower()
        allowed = {"pending", "approved", "rejected", "completed"}
        if normalized not in allowed:
            raise ValueError(f"status must be one of {sorted(allowed)}")
        return normalized


class TransferHistory(Base):
    """Immutable audit log of completed inter-facility medicine transfers."""

    __tablename__ = "transfer_history"
    __table_args__ = (
        CheckConstraint("transferred_quantity > 0", name="ck_transfer_history_qty_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("transfer_proposals.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    source_facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("healthcare_facilities.id", ondelete="CASCADE"), nullable=False
    )
    target_facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("healthcare_facilities.id", ondelete="CASCADE"), nullable=False
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False
    )
    batch_allocations_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    transferred_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    donor_stock_before: Mapped[int] = mapped_column(Integer, nullable=False)
    donor_stock_after: Mapped[int] = mapped_column(Integer, nullable=False)
    receiver_stock_before: Mapped[int] = mapped_column(Integer, nullable=False)
    receiver_stock_after: Mapped[int] = mapped_column(Integer, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    proposal: Mapped["TransferProposal"] = relationship(back_populates="history_records")


class ProcurementSuggestion(Base):
    """Simulated medicine procurement recommendation and review workflow record."""

    __tablename__ = "procurement_suggestions"
    __table_args__ = (
        CheckConstraint("recommended_quantity > 0", name="ck_procurement_rec_qty_positive"),
        CheckConstraint(
            "approved_quantity IS NULL OR approved_quantity > 0",
            name="ck_procurement_app_qty_positive",
        ),
        CheckConstraint("estimated_unit_cost >= 0", name="ck_procurement_unit_cost_non_neg"),
        CheckConstraint("estimated_total_cost >= 0", name="ck_procurement_total_cost_non_neg"),
        CheckConstraint(
            "priority IN ('URGENT', 'HIGH', 'MEDIUM', 'LOW')",
            name="ck_procurement_valid_priority",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_procurement_valid_status",
        ),
        Index(
            "uq_procurement_active_fac_med",
            "facility_id",
            "medicine_id",
            unique=True,
            sqlite_where=text("status IN ('PENDING', 'APPROVED')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("healthcare_facilities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    current_stock: Mapped[int] = mapped_column(Integer, nullable=False)
    safety_stock: Mapped[int] = mapped_column(Integer, nullable=False)
    minimum_stock: Mapped[int] = mapped_column(Integer, nullable=False)
    reorder_point: Mapped[int] = mapped_column(Integer, nullable=False)
    max_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    forecast_daily_demand: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    days_of_stock_remaining: Mapped[float | None] = mapped_column(Float, nullable=True)
    stockout_risk: Mapped[str] = mapped_column(String(32), nullable=False)

    incoming_shipments_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active_transfers_in_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    target_coverage_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    target_stock_level: Mapped[int] = mapped_column(Integer, nullable=False)

    recommended_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    approved_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_unit_cost: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    estimated_total_cost: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    expected_stock_before_procurement: Mapped[int] = mapped_column(Integer, nullable=False)
    expected_stock_after_procurement: Mapped[int] = mapped_column(Integer, nullable=False)

    priority: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    priority_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    decision_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    facility: Mapped["HealthcareFacility"] = relationship()
    medicine: Mapped["Medicine"] = relationship()

    @validates("recommended_quantity")
    def _validate_rec_qty(self, _key: str, value: int) -> int:
        if value is None or value <= 0:
            raise ValueError("recommended_quantity must be greater than 0")
        return value

    @validates("approved_quantity")
    def _validate_app_qty(self, _key: str, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("approved_quantity must be greater than 0")
        return value

    @validates("status")
    def _validate_status(self, _key: str, value: str) -> str:
        normalized = (value or "").strip().upper()
        allowed = {"PENDING", "APPROVED", "REJECTED"}
        if normalized not in allowed:
            raise ValueError(f"status must be one of {sorted(allowed)}")
        return normalized
