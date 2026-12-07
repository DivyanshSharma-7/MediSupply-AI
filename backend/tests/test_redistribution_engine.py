"""Automated tests for Phase 5 Smart Medicine Redistribution engine and APIs."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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
    TransferHistory,
    TransferProposal,
)
from app.main import app
from app.services import redistribution_engine as engine_mod
from app.services.redistribution_engine import (
    approve_proposal,
    complete_proposal,
    generate_redistribution_proposals,
    get_redistribution_summary,
    reject_proposal,
)


def _test_settings() -> Settings:
    return Settings(
        forecast_planning_horizon_days=30,
        forecast_weight_7d=0.50,
        forecast_weight_30d=0.35,
        forecast_weight_90d=0.15,
        redistribution_avg_speed_kmh=55.0,
        redistribution_handling_buffer_hours=4.0,
        redistribution_transport_safety_buffer_days=3,
        redistribution_min_remaining_shelf_life_days=7,
        redistribution_max_distance_km=250.0,
        redistribution_receiver_target_days=15,
    )


def _new_memory_session_factory():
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


def _seed_facility_and_meds(
    db: Session,
    today: date,
) -> dict:
    """Create 3 facilities (A receiver, B donor, C distant/clinic) and 2 medicines."""
    fac_a = HealthcareFacility(
        code="FAC-A",
        name="Metro General",
        facility_type="Tertiary",
        city="Metro",
        region="Central",
        bed_capacity=500,
        latitude=37.7749,
        longitude=-122.4194,
    )
    fac_b = HealthcareFacility(
        code="FAC-B",
        name="Northside Hub",
        facility_type="Hub",
        city="Northside",
        region="North",
        bed_capacity=400,
        latitude=37.8715,
        longitude=-122.2730,
    )
    fac_c = HealthcareFacility(
        code="FAC-C",
        name="Valley Clinic",
        facility_type="Clinic",
        city="Valley",
        region="East",
        bed_capacity=100,
        latitude=37.6879,
        longitude=-121.7680,
    )
    med_1 = Medicine(
        sku="MED-1",
        name="Amoxicillin-Clavulanate 1.2g IV",
        generic_name="Amoxicillin / Clavulanate",
        category="Antibiotic",
        unit="vials",
        storage_temp="15-25°C",
        unit_cost=14.0,
        is_critical=True,
    )
    med_2 = Medicine(
        sku="MED-2",
        name="Epinephrine 1mg/mL",
        generic_name="Epinephrine",
        category="Emergency",
        unit="ampoules",
        storage_temp="15-25°C",
        unit_cost=6.5,
        is_critical=True,
    )
    db.add_all([fac_a, fac_b, fac_c, med_1, med_2])
    db.flush()

    def add_consumption(fac_id: int, med_id: int, daily_qty: int):
        for d in range(30):
            db.add(
                ConsumptionHistory(
                    facility_id=fac_id,
                    medicine_id=med_id,
                    date=today - timedelta(days=d),
                    quantity_consumed=daily_qty,
                )
            )

    return {
        "fac_a": fac_a,
        "fac_b": fac_b,
        "fac_c": fac_c,
        "med_1": med_1,
        "med_2": med_2,
        "add_consumption": add_consumption,
    }


def test_genuine_shortage_donor_surplus_fefo_and_bounds():
    SessionLocal = _new_memory_session_factory()
    today = date.today()
    cfg = _test_settings()

    with SessionLocal() as db:
        ctx = _seed_facility_and_meds(db, today)
        fac_a, fac_b = ctx["fac_a"], ctx["fac_b"]
        med_1, med_2 = ctx["med_1"], ctx["med_2"]

        # Receiver FAC-A: 40 units of MED-1, safety=100, min=200, demand=20/day -> shortage = 15*20 + 200 - 40 = 460
        db.add(
            Inventory(
                facility_id=fac_a.id,
                medicine_id=med_1.id,
                quantity_on_hand=40,
                minimum_stock=200,
                safety_stock=100,
                reorder_point=250,
                max_capacity=1000,
            )
        )
        db.add(
            MedicineBatch(
                facility_id=fac_a.id,
                medicine_id=med_1.id,
                batch_number="A-M1-01",
                quantity=40,
                manufacture_date=today - timedelta(days=60),
                expiry_date=today + timedelta(days=90),
                supplier_name="S1",
                status="active",
            )
        )
        ctx["add_consumption"](fac_a.id, med_1.id, 20)

        # Donor FAC-B: usable=900, min=200, safety=100, demand=10/day -> reserve=200+300=500 -> surplus=400
        # Include expired (100), quarantined (80), insufficient shelf-life 2d (70), and valid FEFO batches (150 exp 12d, 300 exp 40d, 450 exp 180d)
        db.add(
            Inventory(
                facility_id=fac_b.id,
                medicine_id=med_1.id,
                quantity_on_hand=900,
                minimum_stock=200,
                safety_stock=100,
                reorder_point=250,
                max_capacity=1500,
            )
        )
        db.add_all(
            [
                MedicineBatch(
                    facility_id=fac_b.id,
                    medicine_id=med_1.id,
                    batch_number="B-EXPIRED",
                    quantity=100,
                    manufacture_date=today - timedelta(days=300),
                    expiry_date=today - timedelta(days=2),
                    supplier_name="S1",
                    status="expired",
                ),
                MedicineBatch(
                    facility_id=fac_b.id,
                    medicine_id=med_1.id,
                    batch_number="B-QA",
                    quantity=80,
                    manufacture_date=today - timedelta(days=60),
                    expiry_date=today + timedelta(days=60),
                    supplier_name="S1",
                    status="quarantined",
                ),
                MedicineBatch(
                    facility_id=fac_b.id,
                    medicine_id=med_1.id,
                    batch_number="B-TOO-SHORT-2D",
                    quantity=70,
                    manufacture_date=today - timedelta(days=350),
                    expiry_date=today + timedelta(days=2),
                    supplier_name="S1",
                    status="near_expiry",
                ),
                MedicineBatch(
                    facility_id=fac_b.id,
                    medicine_id=med_1.id,
                    batch_number="B-FEFO-1-12D",
                    quantity=150,
                    manufacture_date=today - timedelta(days=300),
                    expiry_date=today + timedelta(days=12),
                    supplier_name="S1",
                    status="near_expiry",
                ),
                MedicineBatch(
                    facility_id=fac_b.id,
                    medicine_id=med_1.id,
                    batch_number="B-FEFO-2-40D",
                    quantity=300,
                    manufacture_date=today - timedelta(days=120),
                    expiry_date=today + timedelta(days=40),
                    supplier_name="S1",
                    status="active",
                ),
                MedicineBatch(
                    facility_id=fac_b.id,
                    medicine_id=med_1.id,
                    batch_number="B-FEFO-3-180D",
                    quantity=450,
                    manufacture_date=today - timedelta(days=30),
                    expiry_date=today + timedelta(days=180),
                    supplier_name="S1",
                    status="active",
                ),
            ]
        )
        ctx["add_consumption"](fac_b.id, med_1.id, 10)

        # Exact medicine matching check: FAC-A also critically low on MED-2, FAC-B has NO MED-2
        db.add(
            Inventory(
                facility_id=fac_a.id,
                medicine_id=med_2.id,
                quantity_on_hand=10,
                minimum_stock=80,
                safety_stock=40,
                reorder_point=100,
                max_capacity=400,
            )
        )
        db.add(
            MedicineBatch(
                facility_id=fac_a.id,
                medicine_id=med_2.id,
                batch_number="A-M2-01",
                quantity=10,
                manufacture_date=today - timedelta(days=60),
                expiry_date=today + timedelta(days=90),
                supplier_name="S1",
                status="active",
            )
        )
        ctx["add_consumption"](fac_a.id, med_2.id, 10)
        db.commit()

        res = generate_redistribution_proposals(db=db, as_of_date=today, settings=cfg)
        assert res.generated_count == 1
        assert res.unmet_shortages_count == 1

        # MED-2 has no eligible donor
        unmet = res.unmet_shortages[0]
        assert unmet.medicine_sku == "MED-2"
        assert "No other facility holds transferable surplus" in unmet.reason

        # MED-1 recommendation bounds & FEFO allocation:
        # Usable at FAC-B = 70 + 150 + 300 + 450 = 970 (expired 100 and QA 80 excluded).
        # Reserve = 200 + 30*10 = 500 -> surplus = 970 - 500 = 470.
        # Shortage at FAC-A = 15*20 + 200 - 40 = 460 -> transfer_qty = min(470, 900_eligible, 460) = 460!
        #Wait: 70 (2d) is excluded (<7d), leaving 150 + 300 + 450 = 900 eligible!
        p = res.proposals[0]
        assert p.source_facility_code == "FAC-B"
        assert p.target_facility_code == "FAC-A"
        assert p.medicine_sku == "MED-1"
        assert p.proposed_quantity == 460
        assert p.donor_stock_after == 970 - 460  # >= 500 protected reserve!
        assert p.donor_stock_after >= 500

        # Selected batches must exclude B-EXPIRED, B-QA, B-TOO-SHORT-2D and follow FEFO: 150 from 12D, 300 from 40D, 10 from 180D
        batch_nums = [b.batch_number for b in p.selected_batches]
        assert batch_nums == ["B-FEFO-1-12D", "B-FEFO-2-40D", "B-FEFO-3-180D"]
        assert [b.quantity for b in p.selected_batches] == [150, 300, 10]
        assert p.is_simulated_logistics is True
        assert p.distance_km > 0 and p.estimated_transport_hours > 0

        # Generating recommendations must NOT mutate inventory
        assert db.scalar(select(Inventory).where(Inventory.facility_id == fac_b.id, Inventory.medicine_id == med_1.id)).quantity_on_hand == 900
        assert db.scalar(select(Inventory).where(Inventory.facility_id == fac_a.id, Inventory.medicine_id == med_1.id)).quantity_on_hand == 40


def test_donor_safety_and_minimum_stock_protection_blocks_large_inventory():
    SessionLocal = _new_memory_session_factory()
    today = date.today()
    cfg = _test_settings()

    with SessionLocal() as db:
        ctx = _seed_facility_and_meds(db, today)
        fac_a, fac_b = ctx["fac_a"], ctx["fac_b"]
        med_1 = ctx["med_1"]

        # Receiver needs stock
        db.add(
            Inventory(
                facility_id=fac_a.id,
                medicine_id=med_1.id,
                quantity_on_hand=15,
                minimum_stock=100,
                safety_stock=50,
                reorder_point=130,
                max_capacity=500,
            )
        )
        db.add(
            MedicineBatch(
                facility_id=fac_a.id,
                medicine_id=med_1.id,
                batch_number="A-1",
                quantity=15,
                manufacture_date=today - timedelta(days=50),
                expiry_date=today + timedelta(days=90),
                supplier_name="S1",
                status="active",
            )
        )
        ctx["add_consumption"](fac_a.id, med_1.id, 10)

        # Donor has seemingly large stock (600), min=200, demand=15/day -> reserve=200+450=650 > 600 -> 0 surplus!
        db.add(
            Inventory(
                facility_id=fac_b.id,
                medicine_id=med_1.id,
                quantity_on_hand=600,
                minimum_stock=200,
                safety_stock=100,
                reorder_point=250,
                max_capacity=1200,
            )
        )
        db.add(
            MedicineBatch(
                facility_id=fac_b.id,
                medicine_id=med_1.id,
                batch_number="B-1",
                quantity=600,
                manufacture_date=today - timedelta(days=50),
                expiry_date=today + timedelta(days=180),
                supplier_name="S1",
                status="active",
            )
        )
        ctx["add_consumption"](fac_b.id, med_1.id, 15)
        db.commit()

        res = generate_redistribution_proposals(db=db, as_of_date=today, settings=cfg)
        assert res.generated_count == 0
        assert res.unmet_shortages_count == 1


def test_approve_reject_complete_rollback_and_competing_reservations():
    SessionLocal = _new_memory_session_factory()
    today = date.today()
    cfg = _test_settings()

    with SessionLocal() as db:
        ctx = _seed_facility_and_meds(db, today)
        fac_a, fac_b, fac_c = ctx["fac_a"], ctx["fac_b"], ctx["fac_c"]
        med_1 = ctx["med_1"]

        # Receiver A: stock 10, min 110, safety 60, demand 10/day -> days=1.0d, shortage 15*10+110-10=250
        db.add(Inventory(facility_id=fac_a.id, medicine_id=med_1.id, quantity_on_hand=10, minimum_stock=110, safety_stock=60, reorder_point=150, max_capacity=600))
        db.add(MedicineBatch(facility_id=fac_a.id, medicine_id=med_1.id, batch_number="A-01", quantity=10, manufacture_date=today - timedelta(days=40), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        ctx["add_consumption"](fac_a.id, med_1.id, 10)

        # Receiver C: stock 10, min 80, safety 40, demand 6/day -> shortage 15*6+80-10=160
        db.add(Inventory(facility_id=fac_c.id, medicine_id=med_1.id, quantity_on_hand=10, minimum_stock=80, safety_stock=40, reorder_point=100, max_capacity=400))
        db.add(MedicineBatch(facility_id=fac_c.id, medicine_id=med_1.id, batch_number="C-01", quantity=10, manufacture_date=today - timedelta(days=40), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        ctx["add_consumption"](fac_c.id, med_1.id, 6)

        # Donor B: stock 600, min 150, safety 80, demand 5/day -> reserve 150+150=300 -> total surplus 300
        # Batch B-LONG has >55 chars to test 64-char target batch truncation & uniqueness
        long_batch_name = "B-VERY-LONG-SOURCE-BATCH-NUMBER-FOR-EXPIRY-TRACKING-00001"
        db.add(Inventory(facility_id=fac_b.id, medicine_id=med_1.id, quantity_on_hand=600, minimum_stock=150, safety_stock=80, reorder_point=180, max_capacity=1000))
        b_donor = MedicineBatch(facility_id=fac_b.id, medicine_id=med_1.id, batch_number=long_batch_name, quantity=600, manufacture_date=today - timedelta(days=40), expiry_date=today + timedelta(days=150), supplier_name="S1", status="active")
        db.add(b_donor)
        ctx["add_consumption"](fac_b.id, med_1.id, 5)
        db.commit()

        gen = generate_redistribution_proposals(db=db, as_of_date=today, settings=cfg)
        assert gen.generated_count == 2  # A gets 250, C gets remaining 50!
        p_a = next(p for p in gen.proposals if p.target_facility_code == "FAC-A")
        p_c = next(p for p in gen.proposals if p.target_facility_code == "FAC-C")
        assert p_a.proposed_quantity == 250
        assert p_c.proposed_quantity == 50

        # Excessive approval (> surplus) must be rejected with 422
        with pytest.raises(Exception) as exc_excess:
            approve_proposal(db, p_a.id, approved_quantity=350, as_of_date=today, settings=cfg)
        assert exc_excess.value.status_code == 422

        # Approve p_a with custom override 220 (less than 250) -> no inventory mutation, recalculated impact!
        approved_a = approve_proposal(db, p_a.id, approved_quantity=220, decision_notes="Override 220", as_of_date=today, settings=cfg)
        assert approved_a.status == "APPROVED"
        assert approved_a.approved_quantity == 220
        assert approved_a.donor_stock_after == 600 - 220
        assert approved_a.receiver_stock_after == 10 + 220
        assert "adjusted to 220" in approved_a.explanation
        assert db.scalar(select(Inventory).where(Inventory.facility_id == fac_b.id, Inventory.medicine_id == med_1.id)).quantity_on_hand == 600

        # Competing approval on p_c for 100 (> remaining unreserved surplus 300-220=80) must FAIL (422)
        with pytest.raises(Exception) as exc_comp:
            approve_proposal(db, p_c.id, approved_quantity=100, as_of_date=today, settings=cfg)
        assert exc_comp.value.status_code == 422

        # Reject p_c -> status REJECTED, no inventory mutation
        rejected_c = reject_proposal(db, p_c.id, decision_notes="Covered elsewhere")
        assert rejected_c.status == "REJECTED"
        assert db.scalar(select(Inventory).where(Inventory.facility_id == fac_b.id, Inventory.medicine_id == med_1.id)).quantity_on_hand == 600

        # Simulate mid-transaction failure during complete_proposal -> full rollback!
        orig_add = db.add

        def fail_on_history(obj):
            if isinstance(obj, TransferHistory):
                raise RuntimeError("Simulated DB write failure")
            return orig_add(obj)

        db.add = fail_on_history  # type: ignore[method-assign]
        with pytest.raises(RuntimeError):
            complete_proposal(db, p_a.id, as_of_date=today, settings=cfg)
        db.add = orig_add  # type: ignore[method-assign]

        # After rollback, proposal must STILL be APPROVED and stock untouched!
        assert db.get(TransferProposal, p_a.id).status == "approved"
        assert db.scalar(select(Inventory).where(Inventory.facility_id == fac_b.id, Inventory.medicine_id == med_1.id)).quantity_on_hand == 600
        assert db.scalar(select(Inventory).where(Inventory.facility_id == fac_a.id, Inventory.medicine_id == med_1.id)).quantity_on_hand == 10
        assert db.scalars(select(TransferHistory)).all() == []

        # Complete p_a cleanly
        completed_a = complete_proposal(db, p_a.id, notes="Dispatched", as_of_date=today, settings=cfg)
        assert completed_a.status == "COMPLETED"
        assert completed_a.donor_stock_before == 600
        assert completed_a.donor_stock_after == 380
        assert completed_a.receiver_stock_before == 10
        assert completed_a.receiver_stock_after == 230

        # Verify donor batch, receiver batch (<= 64 chars), and TransferHistory
        db.refresh(b_donor)
        assert b_donor.quantity == 380
        rec_batches = db.scalars(select(MedicineBatch).where(MedicineBatch.facility_id == fac_a.id, MedicineBatch.medicine_id == med_1.id)).all()
        transferred_batch = next(b for b in rec_batches if f"-TR{p_a.id}" in b.batch_number)
        assert len(transferred_batch.batch_number) <= 64
        assert transferred_batch.quantity == 220
        assert transferred_batch.expiry_date == b_donor.expiry_date

        hist = db.scalar(select(TransferHistory).where(TransferHistory.proposal_id == p_a.id))
        assert hist is not None and hist.transferred_quantity == 220

        # Duplicate completion must be rejected with 409 Conflict and leave stock unchanged
        with pytest.raises(Exception) as exc_dup:
            complete_proposal(db, p_a.id, as_of_date=today, settings=cfg)
        assert exc_dup.value.status_code == 409
        assert db.scalar(select(Inventory).where(Inventory.facility_id == fac_b.id, Inventory.medicine_id == med_1.id)).quantity_on_hand == 380


def test_receiver_shortage_disappearing_before_completion_rejected_409():
    SessionLocal = _new_memory_session_factory()
    today = date.today()
    cfg = _test_settings()

    with SessionLocal() as db:
        ctx = _seed_facility_and_meds(db, today)
        fac_a, fac_b = ctx["fac_a"], ctx["fac_b"]
        med_1 = ctx["med_1"]

        inv_a = Inventory(facility_id=fac_a.id, medicine_id=med_1.id, quantity_on_hand=20, minimum_stock=100, safety_stock=50, reorder_point=130, max_capacity=1200)
        b_a = MedicineBatch(facility_id=fac_a.id, medicine_id=med_1.id, batch_number="A-1", quantity=20, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=150), supplier_name="S1", status="active")
        inv_b = Inventory(facility_id=fac_b.id, medicine_id=med_1.id, quantity_on_hand=700, minimum_stock=100, safety_stock=50, reorder_point=130, max_capacity=1200)
        b_b = MedicineBatch(facility_id=fac_b.id, medicine_id=med_1.id, batch_number="B-1", quantity=700, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=150), supplier_name="S1", status="active")
        db.add_all([inv_a, b_a, inv_b, b_b])
        ctx["add_consumption"](fac_a.id, med_1.id, 10)
        ctx["add_consumption"](fac_b.id, med_1.id, 5)
        db.commit()

        gen = generate_redistribution_proposals(db=db, as_of_date=today, settings=cfg)
        p = gen.proposals[0]
        approve_proposal(db, p.id, as_of_date=today, settings=cfg)

        # Receiver receives emergency replenishment outside transfer -> now SAFE (800 units)
        inv_a.quantity_on_hand = 800
        b_a.quantity = 800
        db.commit()

        with pytest.raises(Exception) as exc:
            complete_proposal(db, p.id, as_of_date=today, settings=cfg)
        assert exc.value.status_code == 409
        assert db.get(TransferProposal, p.id).status == "approved"


def test_concurrent_completion_safety_with_file_sqlite(tmp_path):
    db_file = tmp_path / "concurrent_test.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15.0},
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    today = date.today()
    cfg = _test_settings()

    with SessionLocal() as db:
        ctx = _seed_facility_and_meds(db, today)
        fac_a, fac_b = ctx["fac_a"], ctx["fac_b"]
        med_1 = ctx["med_1"]
        db.add(Inventory(facility_id=fac_a.id, medicine_id=med_1.id, quantity_on_hand=20, minimum_stock=100, safety_stock=50, reorder_point=130, max_capacity=800))
        db.add(MedicineBatch(facility_id=fac_a.id, medicine_id=med_1.id, batch_number="A-1", quantity=20, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        db.add(Inventory(facility_id=fac_b.id, medicine_id=med_1.id, quantity_on_hand=600, minimum_stock=100, safety_stock=50, reorder_point=130, max_capacity=1000))
        db.add(MedicineBatch(facility_id=fac_b.id, medicine_id=med_1.id, batch_number="B-1", quantity=600, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        ctx["add_consumption"](fac_a.id, med_1.id, 10)
        ctx["add_consumption"](fac_b.id, med_1.id, 5)
        db.commit()

        gen = generate_redistribution_proposals(db=db, as_of_date=today, settings=cfg)
        pid = gen.proposals[0].id
        approve_proposal(db, pid, approved_quantity=100, as_of_date=today, settings=cfg)

    def worker():
        with SessionLocal() as thread_db:
            try:
                complete_proposal(thread_db, pid, as_of_date=today, settings=cfg)
                return 200
            except Exception as exc:
                return getattr(exc, "status_code", 500)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: worker(), range(2)))

    assert sorted(results) == [200, 409]
    with SessionLocal() as db:
        inv_b = db.scalar(select(Inventory).where(Inventory.facility_id == fac_b.id, Inventory.medicine_id == med_1.id))
        inv_a = db.scalar(select(Inventory).where(Inventory.facility_id == fac_a.id, Inventory.medicine_id == med_1.id))
        assert inv_b.quantity_on_hand == 500  # Deducted exactly once!
        assert inv_a.quantity_on_hand == 120  # Incremented exactly once!


def test_redistribution_api_endpoints_end_to_end():
    SessionLocal = _new_memory_session_factory()
    today = date.today()
    with SessionLocal() as db:
        ctx = _seed_facility_and_meds(db, today)
        fac_a, fac_b = ctx["fac_a"], ctx["fac_b"]
        med_1 = ctx["med_1"]
        db.add(Inventory(facility_id=fac_a.id, medicine_id=med_1.id, quantity_on_hand=20, minimum_stock=100, safety_stock=50, reorder_point=130, max_capacity=800))
        db.add(MedicineBatch(facility_id=fac_a.id, medicine_id=med_1.id, batch_number="A-1", quantity=20, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        db.add(Inventory(facility_id=fac_b.id, medicine_id=med_1.id, quantity_on_hand=600, minimum_stock=100, safety_stock=50, reorder_point=130, max_capacity=1000))
        db.add(MedicineBatch(facility_id=fac_b.id, medicine_id=med_1.id, batch_number="B-1", quantity=600, manufacture_date=today - timedelta(days=30), expiry_date=today + timedelta(days=120), supplier_name="S1", status="active"))
        ctx["add_consumption"](fac_a.id, med_1.id, 10)
        ctx["add_consumption"](fac_b.id, med_1.id, 5)
        db.commit()

    def override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        gen_res = client.post("/api/v1/redistribution/generate")
        assert gen_res.status_code == 200
        assert gen_res.json()["generated_count"] == 1
        pid = gen_res.json()["proposals"][0]["id"]

        list_res = client.get("/api/v1/redistribution?status=PENDING")
        assert list_res.status_code == 200 and len(list_res.json()) == 1

        sum_res = client.get("/api/v1/redistribution/summary")
        assert sum_res.status_code == 200
        assert sum_res.json()["pending_count"] == 1
        assert sum_res.json()["eligible_donor_facilities_count"] == 1

        det_res = client.get(f"/api/v1/redistribution/{pid}")
        assert det_res.status_code == 200

        app_res = client.post(f"/api/v1/redistribution/{pid}/approve", json={"approved_quantity": 100})
        assert app_res.status_code == 200 and app_res.json()["status"] == "APPROVED"

        comp_res = client.post(f"/api/v1/redistribution/{pid}/complete", json={"notes": "Done"})
        assert comp_res.status_code == 200 and comp_res.json()["status"] == "COMPLETED"

        dup_res = client.post(f"/api/v1/redistribution/{pid}/complete", json={})
        assert dup_res.status_code == 409

        missing_res = client.get("/api/v1/redistribution/99999")
        assert missing_res.status_code == 404
    app.dependency_overrides.clear()
