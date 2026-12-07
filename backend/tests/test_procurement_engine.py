"""Automated unit and API integration tests for Phase 6 Intelligent Procurement."""

from __future__ import annotations

from datetime import date, timedelta
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.db.database import Base, get_db
from app.db.models import (
    ConsumptionHistory,
    HealthcareFacility,
    IncomingShipment,
    Inventory,
    Medicine,
    MedicineBatch,
    ProcurementSuggestion,
    TransferProposal,
)
from app.main import app
from app.services.procurement_engine import (
    approve_procurement_suggestion,
    generate_procurement_suggestions,
    get_procurement_summary,
    reject_procurement_suggestion,
)


def _proc_settings() -> Settings:
    return Settings(
        forecast_planning_horizon_days=30,
        forecast_weight_7d=0.50,
        forecast_weight_30d=0.35,
        forecast_weight_90d=0.15,
        procurement_default_lead_time_days=7,
        procurement_target_coverage_days=30,
        procurement_include_pending_transfers=True,
    )


def _new_session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _seed_base(db: Session, today: date):
    fac_a = HealthcareFacility(
        code="FAC-A",
        name="Metro General",
        facility_type="Tertiary",
        city="Metro",
        region="Central",
        bed_capacity=500,
    )
    fac_b = HealthcareFacility(
        code="FAC-B",
        name="Northside Hub",
        facility_type="Hub",
        city="Northside",
        region="North",
        bed_capacity=400,
    )
    med_1 = Medicine(
        sku="MED-1",
        name="Amoxicillin 1.2g IV",
        generic_name="Amoxicillin",
        category="Antibiotic",
        unit="vials",
        storage_temp="15-25°C",
        unit_cost=12.50,
        is_critical=True,
    )
    med_2 = Medicine(
        sku="MED-2",
        name="Paracetamol 500mg",
        generic_name="Acetaminophen",
        category="Analgesic",
        unit="tablets",
        storage_temp="15-25°C",
        unit_cost=0.50,
        is_critical=False,
    )
    med_3 = Medicine(
        sku="MED-3",
        name="Insulin Glargine",
        generic_name="Insulin",
        category="Endocrine",
        unit="pens",
        storage_temp="2-8°C",
        unit_cost=30.00,
        is_critical=True,
    )
    db.add_all([fac_a, fac_b, med_1, med_2, med_3])
    db.flush()

    def add_consumption(fac_id: int, med_id: int, daily: int):
        for d in range(30):
            db.add(
                ConsumptionHistory(
                    facility_id=fac_id,
                    medicine_id=med_id,
                    date=today - timedelta(days=d),
                    quantity_consumed=daily,
                )
            )

    return fac_a, fac_b, med_1, med_2, med_3, add_consumption


def test_procurement_calculations_shipments_transfers_and_urgency():
    SessionLocal = _new_session_factory()
    today = date.today()
    cfg = _proc_settings()

    with SessionLocal() as db:
        fac_a, fac_b, med_1, med_2, med_3, add_cons = _seed_base(db, today)

        # 1. MED-1 at FAC-A: stock=50 (plus expired 30 excluded!), safety=100, min=200, demand=10/day
        #    Incoming shipment = +100, Active inbound transfer = +80 -> effective_supply = 50 + 100 + 80 = 230
        #    Target = 100 + (7 + 30) * 10 = 470 -> recommended = 470 - 230 = 240, cost = 240 * 12.50 = 3000.0
        #    Since stock (50) <= safety (100) and days remaining = 5 <= 7d -> URGENT!
        db.add(Inventory(facility_id=fac_a.id, medicine_id=med_1.id, quantity_on_hand=50, minimum_stock=200, safety_stock=100, reorder_point=250, max_capacity=1000))
        db.add(MedicineBatch(facility_id=fac_a.id, medicine_id=med_1.id, batch_number="A-M1-VALID", quantity=50, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        db.add(MedicineBatch(facility_id=fac_a.id, medicine_id=med_1.id, batch_number="A-M1-EXP", quantity=30, manufacture_date=today - timedelta(days=360), expiry_date=today - timedelta(days=2), supplier_name="S1", status="expired"))
        db.add(IncomingShipment(facility_id=fac_a.id, medicine_id=med_1.id, purchase_order_number="PO-101", supplier_name="S1", quantity=100, order_date=today - timedelta(days=2), expected_delivery_date=today + timedelta(days=4), status="in_transit"))
        db.add(TransferProposal(source_facility_id=fac_b.id, target_facility_id=fac_a.id, medicine_id=med_1.id, proposed_quantity=80, status="pending", reason="Test transfer"))
        add_cons(fac_a.id, med_1.id, 10)

        # 2. MED-2 at FAC-A: stock=20, demand=10/day, BUT incoming shipment of +500 covers full 470 target -> NO procurement!
        db.add(Inventory(facility_id=fac_a.id, medicine_id=med_2.id, quantity_on_hand=20, minimum_stock=200, safety_stock=100, reorder_point=250, max_capacity=1000))
        db.add(MedicineBatch(facility_id=fac_a.id, medicine_id=med_2.id, batch_number="A-M2-1", quantity=20, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        db.add(IncomingShipment(facility_id=fac_a.id, medicine_id=med_2.id, purchase_order_number="PO-102", supplier_name="S1", quantity=500, order_date=today - timedelta(days=1), expected_delivery_date=today + timedelta(days=2), status="in_transit"))
        add_cons(fac_a.id, med_2.id, 10)

        # 3. MED-3 at FAC-A: zero consumption, stock=30 < min=100 (safety=50) -> target=100, order=70, priority=URGENT (stock<=safety)
        db.add(Inventory(facility_id=fac_a.id, medicine_id=med_3.id, quantity_on_hand=30, minimum_stock=100, safety_stock=50, reorder_point=120, max_capacity=400))
        db.add(MedicineBatch(facility_id=fac_a.id, medicine_id=med_3.id, batch_number="A-M3-1", quantity=30, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        add_cons(fac_a.id, med_3.id, 0)

        # 4. MED-1 at FAC-B: SAFE with ample stock (800, demand=5/day -> 37*5+100=285) -> NO procurement!
        db.add(Inventory(facility_id=fac_b.id, medicine_id=med_1.id, quantity_on_hand=800, minimum_stock=150, safety_stock=80, reorder_point=200, max_capacity=1500))
        db.add(MedicineBatch(facility_id=fac_b.id, medicine_id=med_1.id, batch_number="B-M1-1", quantity=800, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=180), supplier_name="S1", status="active"))
        add_cons(fac_b.id, med_1.id, 5)
        db.commit()

        gen = generate_procurement_suggestions(db=db, as_of_date=today, settings=cfg)
        assert gen.generated_count == 2  # Only FAC-A MED-1 and FAC-A MED-3!
        by_sku = {s.medicine_sku: s for s in gen.suggestions}

        assert "MED-2" not in by_sku
        assert set(by_sku.keys()) == {"MED-1", "MED-3"}

        s1 = by_sku["MED-1"]
        assert s1.current_stock == 50
        assert s1.incoming_shipments_qty == 100
        assert s1.active_transfers_in_qty == 80
        assert s1.expected_stock_before_procurement == 230
        assert s1.target_stock_level == 470
        assert s1.recommended_quantity == 240
        assert s1.expected_stock_after_procurement == 470
        assert s1.estimated_unit_cost == 12.50
        assert s1.estimated_total_cost == 3000.00
        assert s1.priority == "URGENT"
        assert s1.is_simulated_pricing is True
        assert s1.is_simulated_lead_time is True

        s3 = by_sku["MED-3"]
        assert s3.forecast_daily_demand == 0.0
        assert s3.target_stock_level == 100
        assert s3.recommended_quantity == 70
        assert s3.estimated_total_cost == 2100.00
        assert s3.priority == "URGENT"


def test_deduplication_approval_rejection_and_no_live_po_mutation():
    SessionLocal = _new_session_factory()
    today = date.today()
    cfg = _proc_settings()

    with SessionLocal() as db:
        fac_a, _, med_1, med_2, _, add_cons = _seed_base(db, today)
        db.add(Inventory(facility_id=fac_a.id, medicine_id=med_1.id, quantity_on_hand=150, minimum_stock=200, safety_stock=80, reorder_point=240, max_capacity=800))
        db.add(MedicineBatch(facility_id=fac_a.id, medicine_id=med_1.id, batch_number="A-1", quantity=150, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        add_cons(fac_a.id, med_1.id, 10)  # HIGH risk (below min 200, above safety 80)

        db.add(Inventory(facility_id=fac_a.id, medicine_id=med_2.id, quantity_on_hand=310, minimum_stock=200, safety_stock=100, reorder_point=250, max_capacity=900))
        db.add(MedicineBatch(facility_id=fac_a.id, medicine_id=med_2.id, batch_number="A-2", quantity=310, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        add_cons(fac_a.id, med_2.id, 10)  # MEDIUM risk (day 30 = 10 -> below min, stock > min)
        db.commit()

        gen1 = generate_procurement_suggestions(db=db, as_of_date=today, settings=cfg)
        assert gen1.generated_count == 2
        by_sku = {s.medicine_sku: s for s in gen1.suggestions}
        assert by_sku["MED-1"].priority == "HIGH"
        assert by_sku["MED-2"].priority == "HIGH"

        # Approve MED-1 with custom quantity 200
        approved = approve_procurement_suggestion(
            db, by_sku["MED-1"].id, approved_quantity=200, decision_notes="Adjusted batch size"
        )
        assert approved.status == "APPROVED"
        assert approved.approved_quantity == 200
        assert approved.estimated_total_cost == 2500.00
        assert approved.expected_stock_after_procurement == 350

        # Excessive approval (> max_capacity headroom at delivery) rejected 422
        with pytest.raises(Exception) as exc_cap:
            approve_procurement_suggestion(db, by_sku["MED-2"].id, approved_quantity=9999)
        assert exc_cap.value.status_code == 422

        # Reject MED-2
        rejected = reject_procurement_suggestion(db, by_sku["MED-2"].id, decision_notes="Defer")
        assert rejected.status == "REJECTED"

        # Re-running generate keeps APPROVED MED-1 (no duplicate!) and refreshes MED-2 (since old was REJECTED, new PENDING allowed)
        gen2 = generate_procurement_suggestions(db=db, as_of_date=today, settings=cfg)
        assert gen2.existing_approved_kept == 1
        active_med1 = [s for s in gen2.suggestions if s.medicine_sku == "MED-1" and s.status in {"PENDING", "APPROVED"}]
        assert len(active_med1) == 1
        assert active_med1[0].status == "APPROVED"

        # Summary excludes REJECTED from active totals
        summary = get_procurement_summary(db=db, settings=cfg)
        assert summary.approved_count == 1
        assert summary.rejected_count == 1
        assert summary.pending_count == 1
        assert summary.approved_estimated_cost == 2500.00

        # Never creates IncomingShipment or modifies Inventory
        assert db.scalars(select(IncomingShipment)).all() == []
        assert db.scalar(select(Inventory).where(Inventory.facility_id == fac_a.id, Inventory.medicine_id == med_1.id)).quantity_on_hand == 150


def test_procurement_api_endpoints():
    SessionLocal = _new_session_factory()
    today = date.today()
    with SessionLocal() as db:
        fac_a, _, med_1, _, _, add_cons = _seed_base(db, today)
        db.add(Inventory(facility_id=fac_a.id, medicine_id=med_1.id, quantity_on_hand=40, minimum_stock=150, safety_stock=80, reorder_point=200, max_capacity=800))
        db.add(MedicineBatch(facility_id=fac_a.id, medicine_id=med_1.id, batch_number="A-1", quantity=40, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        add_cons(fac_a.id, med_1.id, 10)
        db.commit()

    def override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        gen_res = client.post("/api/v1/procurement/generate")
        assert gen_res.status_code == 200
        assert gen_res.json()["generated_count"] == 1
        sid = gen_res.json()["suggestions"][0]["id"]

        list_res = client.get("/api/v1/procurement?priority=URGENT&status=PENDING")
        assert list_res.status_code == 200 and len(list_res.json()) == 1

        sum_res = client.get("/api/v1/procurement/summary")
        assert sum_res.status_code == 200
        assert sum_res.json()["urgent_count"] == 1

        det_res = client.get(f"/api/v1/procurement/{sid}")
        assert det_res.status_code == 200

        app_res = client.post(f"/api/v1/procurement/{sid}/approve", json={"approved_quantity": 300})
        assert app_res.status_code == 200 and app_res.json()["status"] == "APPROVED"

        dup_app = client.post(f"/api/v1/procurement/{sid}/approve", json={})
        assert dup_app.status_code == 409

        rej_res = client.post(f"/api/v1/procurement/{sid}/reject", json={"decision_notes": "Cancel"})
        assert rej_res.status_code == 200 and rej_res.json()["status"] == "REJECTED"

        missing_res = client.get("/api/v1/procurement/99999")
        assert missing_res.status_code == 404
    app.dependency_overrides.clear()
