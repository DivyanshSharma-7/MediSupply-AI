"""Automated unit and API integration tests for medicine expiry monitoring and FEFO."""

from __future__ import annotations

from datetime import date, timedelta
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.db.database import Base, get_db
from app.db.models import (
    ConsumptionHistory,
    HealthcareFacility,
    Inventory,
    Medicine,
    MedicineBatch,
)
from app.main import app
from app.services.expiry_engine import evaluate_facility_medicine_batches


def _expiry_settings() -> Settings:
    return Settings(
        forecast_weight_7d=0.50,
        forecast_weight_30d=0.35,
        forecast_weight_90d=0.15,
        expiry_critical_days=15,
        expiry_high_days=30,
        expiry_medium_days=60,
    )


def _make_fac_med(unit_cost: float = 12.5) -> tuple[HealthcareFacility, Medicine]:
    fac = HealthcareFacility(
        id=1,
        code="FAC-EXP",
        name="Expiry Test Hospital",
        facility_type="Regional Hub",
        city="Metro",
        region="North",
        bed_capacity=300,
    )
    med = Medicine(
        id=1,
        sku="MED-EXP",
        name="Amoxicillin-Clavulanate 1.2g IV",
        generic_name="Amoxicillin / Clavulanate",
        category="Antibiotic",
        unit="vials",
        storage_temp="15-25°C",
        unit_cost=unit_cost,
        is_critical=True,
    )
    return fac, med


def _make_batch(
    batch_id: int,
    batch_number: str,
    qty: int,
    expiry_date: date,
    fac: HealthcareFacility,
    med: Medicine,
    status: str = "active",
    mfg_date: date | None = None,
) -> MedicineBatch:
    batch = MedicineBatch(
        id=batch_id,
        facility_id=fac.id,
        medicine_id=med.id,
        batch_number=batch_number,
        quantity=qty,
        manufacture_date=mfg_date or (expiry_date - timedelta(days=365)),
        expiry_date=expiry_date,
        supplier_name="Test Supplier",
        status=status,
    )
    batch.facility = fac
    batch.medicine = med
    return batch


def _make_consumption(as_of: date, daily_qty: int, days: int = 90) -> list[ConsumptionHistory]:
    return [
        ConsumptionHistory(
            facility_id=1,
            medicine_id=1,
            date=as_of - timedelta(days=d),
            quantity_consumed=daily_qty,
        )
        for d in range(days)
    ]


def test_expired_and_quarantined_batches_excluded_from_usable_and_fefo():
    as_of = date(2026, 12, 7)
    fac, med = _make_fac_med(unit_cost=10.0)
    history = _make_consumption(as_of, daily_qty=15)

    batches = [
        # Expired by date even though status says active
        _make_batch(1, "EXP-BY-DATE", 40, as_of - timedelta(days=3), fac, med, status="active"),
        # Explicitly marked expired
        _make_batch(2, "EXP-STATUS", 25, as_of - timedelta(days=1), fac, med, status="expired"),
        # Quarantined batch not yet expired
        _make_batch(3, "QA-HOLD", 60, as_of + timedelta(days=10), fac, med, status="quarantined"),
        # Valid active batch
        _make_batch(4, "VALID-ACT", 100, as_of + timedelta(days=20), fac, med, status="active"),
    ]

    analyzed = evaluate_facility_medicine_batches(
        batches=batches,
        consumption_records=history,
        as_of_date=as_of,
        settings=_expiry_settings(),
    )
    by_num = {b.batch_number: b for b in analyzed}

    assert by_num["EXP-BY-DATE"].is_expired is True
    assert by_num["EXP-BY-DATE"].is_usable is False
    assert by_num["EXP-BY-DATE"].usable_quantity == 0
    assert by_num["EXP-BY-DATE"].excluded_quantity == 40
    assert by_num["EXP-BY-DATE"].fefo_priority is None
    assert by_num["EXP-BY-DATE"].risk_category == "EXPIRED"
    assert by_num["EXP-BY-DATE"].recommended_action == "authorized_disposal"
    assert by_num["EXP-BY-DATE"].potential_wastage == 40.0
    assert by_num["EXP-BY-DATE"].potential_wastage_value == 400.0

    assert by_num["EXP-STATUS"].risk_category == "EXPIRED"
    assert by_num["QA-HOLD"].is_quarantined is True
    assert by_num["QA-HOLD"].is_usable is False
    assert by_num["QA-HOLD"].fefo_priority is None
    assert by_num["QA-HOLD"].recommended_action == "quarantine_review"
    assert by_num["QA-HOLD"].risk_category == "CRITICAL"

    assert by_num["VALID-ACT"].is_usable is True
    assert by_num["VALID-ACT"].fefo_priority == 1
    assert by_num["VALID-ACT"].facility_usable_total == 100
    assert by_num["VALID-ACT"].potential_wastage == 0.0


def test_expiry_windows_7d_15d_30d_60d():
    as_of = date(2026, 12, 7)
    fac, med = _make_fac_med()
    history = _make_consumption(as_of, daily_qty=2)  # Low consumption -> all batches have wastage

    batches = [
        _make_batch(1, "B-5D", 100, as_of + timedelta(days=5), fac, med, status="near_expiry"),
        _make_batch(2, "B-14D", 100, as_of + timedelta(days=14), fac, med, status="near_expiry"),
        _make_batch(3, "B-25D", 100, as_of + timedelta(days=25), fac, med, status="near_expiry"),
        _make_batch(4, "B-45D", 100, as_of + timedelta(days=45), fac, med, status="active"),
        _make_batch(5, "B-90D", 100, as_of + timedelta(days=90), fac, med, status="active"),
    ]

    analyzed = evaluate_facility_medicine_batches(batches, history, as_of, _expiry_settings())
    by_num = {b.batch_number: b for b in analyzed}

    assert by_num["B-5D"].expiry_window == "within_7d"
    assert by_num["B-5D"].risk_category == "CRITICAL"

    assert by_num["B-14D"].expiry_window == "within_15d"
    assert by_num["B-14D"].risk_category == "CRITICAL"

    assert by_num["B-25D"].expiry_window == "within_30d"
    assert by_num["B-25D"].risk_category == "HIGH"

    assert by_num["B-45D"].expiry_window == "within_60d"
    assert by_num["B-45D"].risk_category == "MEDIUM"

    assert by_num["B-90D"].expiry_window == "beyond_60d"


def test_zero_consumption_full_wastage_and_value():
    as_of = date(2026, 12, 7)
    fac, med = _make_fac_med(unit_cost=15.0)
    history = _make_consumption(as_of, daily_qty=0)

    batches = [
        _make_batch(1, "ZERO-USE-1", 80, as_of + timedelta(days=12), fac, med, status="near_expiry"),
    ]

    res = evaluate_facility_medicine_batches(batches, history, as_of, _expiry_settings())[0]
    assert res.forecast_daily_demand == 0.0
    assert res.estimated_consumed_before_expiry == 0.0
    assert res.estimated_remaining_at_expiry == 80.0
    assert res.potential_wastage == 80.0
    assert res.potential_wastage_value == 1200.0
    assert res.risk_category == "CRITICAL"
    assert res.recommended_action == "propose_redistribution"


def test_high_consumption_consumes_multiple_batches_with_zero_wastage():
    as_of = date(2026, 12, 7)
    fac, med = _make_fac_med()
    history = _make_consumption(as_of, daily_qty=30)

    # Batch 1: 120 units (4 days of demand) expiring Day 10
    # Batch 2: 180 units (6 days of demand) expiring Day 20 -> finished by Day 10!
    batches = [
        _make_batch(2, "LATE-B2", 180, as_of + timedelta(days=20), fac, med),
        _make_batch(1, "EARLY-B1", 120, as_of + timedelta(days=10), fac, med, status="near_expiry"),
    ]

    analyzed = evaluate_facility_medicine_batches(batches, history, as_of, _expiry_settings())
    by_num = {b.batch_number: b for b in analyzed}

    # FEFO priority must order EARLY-B1 (#1) before LATE-B2 (#2) despite input order
    assert by_num["EARLY-B1"].fefo_priority == 1
    assert by_num["EARLY-B1"].estimated_consumed_before_expiry == 120.0
    assert by_num["EARLY-B1"].potential_wastage == 0.0
    assert by_num["EARLY-B1"].risk_category == "HIGH"
    assert by_num["EARLY-B1"].recommended_action == "prioritize_fefo_dispensing"

    assert by_num["LATE-B2"].fefo_priority == 2
    assert by_num["LATE-B2"].estimated_consumed_before_expiry == 180.0
    assert by_num["LATE-B2"].potential_wastage == 0.0
    assert by_num["LATE-B2"].risk_category == "MEDIUM"


def test_fefo_multi_batch_wastage_manual_arithmetic():
    as_of = date(2026, 12, 7)
    fac, med = _make_fac_med(unit_cost=20.0)
    history = _make_consumption(as_of, daily_qty=10)  # Exactly 10 units/day

    # Batch A: expires Day 10, qty 100 -> consumes 10*10=100, wastage=0, cursor=10.0
    # Batch B: expires Day 20, qty 120 -> window (20-10)*10=100, wastage=20, cursor=20.0
    # Batch C: expires Day 30, qty 150 -> window (30-20)*10=100, wastage=50, cursor=30.0
    batches = [
        _make_batch(30, "BATCH-C", 150, as_of + timedelta(days=30), fac, med),
        _make_batch(10, "BATCH-A", 100, as_of + timedelta(days=10), fac, med, status="near_expiry"),
        _make_batch(20, "BATCH-B", 120, as_of + timedelta(days=20), fac, med, status="near_expiry"),
    ]

    analyzed = evaluate_facility_medicine_batches(batches, history, as_of, _expiry_settings())
    by_num = {b.batch_number: b for b in analyzed}

    assert by_num["BATCH-A"].fefo_priority == 1
    assert by_num["BATCH-A"].estimated_consumed_before_expiry == 100.0
    assert by_num["BATCH-A"].potential_wastage == 0.0

    assert by_num["BATCH-B"].fefo_priority == 2
    assert by_num["BATCH-B"].estimated_consumed_before_expiry == 100.0
    assert by_num["BATCH-B"].potential_wastage == 20.0
    assert by_num["BATCH-B"].potential_wastage_value == 400.0
    assert by_num["BATCH-B"].risk_category == "HIGH"
    assert by_num["BATCH-B"].recommended_action == "propose_redistribution"

    assert by_num["BATCH-C"].fefo_priority == 3
    assert by_num["BATCH-C"].estimated_consumed_before_expiry == 100.0
    assert by_num["BATCH-C"].potential_wastage == 50.0
    assert by_num["BATCH-C"].potential_wastage_value == 1000.0
    assert by_num["BATCH-C"].risk_category == "HIGH"


@pytest.fixture()
def expiry_api_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    today = date.today()
    with TestingSessionLocal() as db:
        fac = HealthcareFacility(
            code="FAC-E1",
            name="Expiry Hub",
            facility_type="Hub",
            city="Metro",
            region="North",
            bed_capacity=250,
        )
        med = Medicine(
            sku="MED-E1",
            name="Insulin Glargine",
            generic_name="Insulin",
            category="Endocrine",
            unit="pens",
            storage_temp="2-8°C",
            unit_cost=30.0,
            is_critical=True,
        )
        db.add_all([fac, med])
        db.flush()

        db.add(
            Inventory(
                facility_id=fac.id,
                medicine_id=med.id,
                quantity_on_hand=150,
                minimum_stock=80,
                safety_stock=40,
                reorder_point=100,
                max_capacity=400,
            )
        )
        b_exp = MedicineBatch(
            facility_id=fac.id,
            medicine_id=med.id,
            batch_number="EXP-001",
            quantity=20,
            manufacture_date=today - timedelta(days=370),
            expiry_date=today - timedelta(days=5),
            supplier_name="Nordic",
            status="expired",
        )
        b_near = MedicineBatch(
            facility_id=fac.id,
            medicine_id=med.id,
            batch_number="NEAR-007",
            quantity=100,
            manufacture_date=today - timedelta(days=300),
            expiry_date=today + timedelta(days=6),
            supplier_name="Nordic",
            status="near_expiry",
        )
        b_act = MedicineBatch(
            facility_id=fac.id,
            medicine_id=med.id,
            batch_number="ACT-120",
            quantity=50,
            manufacture_date=today - timedelta(days=30),
            expiry_date=today + timedelta(days=120),
            supplier_name="Nordic",
            status="active",
        )
        db.add_all([b_exp, b_near, b_act])
        for d in range(30):
            db.add(
                ConsumptionHistory(
                    facility_id=fac.id,
                    medicine_id=med.id,
                    date=today - timedelta(days=d),
                    quantity_consumed=5,
                )
            )
        db.commit()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_expiry_api_endpoints(expiry_api_client: TestClient):
    summary_res = expiry_api_client.get("/api/v1/expiry/summary")
    assert summary_res.status_code == 200
    summary = summary_res.json()
    assert summary["total_batches"] == 3
    assert summary["expired_batches_count"] == 1
    assert summary["within_7d_count"] == 1
    assert summary["total_usable_units"] == 150
    assert summary["total_excluded_units"] == 20

    win7_res = expiry_api_client.get("/api/v1/expiry?expiry_window=7")
    assert win7_res.status_code == 200
    win7 = win7_res.json()
    assert len(win7) == 1
    assert win7[0]["batch_number"] == "NEAR-007"
    assert win7[0]["risk_category"] == "CRITICAL"

    exp_res = expiry_api_client.get("/api/v1/expiry?risk=EXPIRED")
    assert exp_res.status_code == 200
    assert len(exp_res.json()) == 1

    detail_res = expiry_api_client.get(f"/api/v1/expiry/{win7[0]['batch_id']}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert len(detail["fefo_queue"]) == 3
    assert detail["fefo_queue"][0]["batch_number"] == "NEAR-007"
    assert detail["fefo_queue"][0]["fefo_priority"] == 1
    assert detail["fefo_queue"][2]["fefo_priority"] is None

    missing_res = expiry_api_client.get("/api/v1/expiry/99999")
    assert missing_res.status_code == 404
