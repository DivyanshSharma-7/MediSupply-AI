"""Automated unit and API integration tests for MediSupply AI stockout intelligence."""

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
    IncomingShipment,
    Inventory,
    Medicine,
    MedicineBatch,
)
from app.main import app
from app.services.stockout_engine import evaluate_inventory_prediction


def _default_settings() -> Settings:
    return Settings(
        forecast_planning_horizon_days=30,
        forecast_weight_7d=0.50,
        forecast_weight_30d=0.35,
        forecast_weight_90d=0.15,
        forecast_trend_threshold_pct=10.0,
        risk_medium_min_stock_buffer_ratio=1.25,
        risk_medium_stockout_window_days=45,
    )


def _make_pair(
    quantity_on_hand: int = 100,
    safety_stock: int = 30,
    minimum_stock: int = 60,
    reorder_point: int = 80,
    max_capacity: int = 500,
) -> tuple[HealthcareFacility, Medicine, Inventory]:
    facility = HealthcareFacility(
        id=1,
        code="FAC-TEST",
        name="Test Hospital",
        facility_type="General",
        city="Test City",
        region="Test Region",
        bed_capacity=200,
    )
    medicine = Medicine(
        id=1,
        sku="MED-TEST",
        name="Test Medicine 100mg",
        generic_name="Test Generic",
        category="Antibiotic",
        unit="vials",
        storage_temp="15-25°C",
        unit_cost=10.0,
        is_critical=True,
    )
    inventory = Inventory(
        id=1,
        facility_id=1,
        medicine_id=1,
        quantity_on_hand=quantity_on_hand,
        minimum_stock=minimum_stock,
        safety_stock=safety_stock,
        reorder_point=reorder_point,
        max_capacity=max_capacity,
    )
    inventory.facility = facility
    inventory.medicine = medicine
    return facility, medicine, inventory


def _make_history(
    as_of: date,
    daily_values: list[int],
) -> list[ConsumptionHistory]:
    """Build ConsumptionHistory ordered oldest -> as_of."""
    total_days = len(daily_values)
    records = []
    for idx, qty in enumerate(daily_values):
        dt = as_of - timedelta(days=(total_days - 1 - idx))
        records.append(
            ConsumptionHistory(
                facility_id=1,
                medicine_id=1,
                date=dt,
                quantity_consumed=qty,
            )
        )
    return records


def test_zero_inventory_classified_critical():
    as_of = date(2026, 12, 7)
    _, _, inv = _make_pair(quantity_on_hand=0, safety_stock=20, minimum_stock=50)
    history = _make_history(as_of, [10] * 30)

    res = evaluate_inventory_prediction(
        inventory=inv,
        batches=[],
        consumption_records=history,
        shipments=[],
        as_of_date=as_of,
        settings=_default_settings(),
    )

    assert res.current_stock == 0
    assert res.days_of_stock_remaining == 0.0
    assert res.projected_days_until_stockout == 0
    assert res.projected_stockout_date == as_of
    assert res.projected_stock_7d == 0.0
    assert res.risk_category == "CRITICAL"


def test_zero_consumption_safe_and_no_stockout():
    as_of = date(2026, 12, 7)
    _, _, inv = _make_pair(quantity_on_hand=200, safety_stock=30, minimum_stock=60)
    history = _make_history(as_of, [0] * 90)

    res = evaluate_inventory_prediction(
        inventory=inv,
        batches=[],
        consumption_records=history,
        shipments=[],
        as_of_date=as_of,
        settings=_default_settings(),
    )

    assert res.avg_7d_consumption == 0.0
    assert res.avg_30d_consumption == 0.0
    assert res.avg_90d_consumption == 0.0
    assert res.forecast_daily_demand == 0.0
    assert res.days_of_stock_remaining is None
    assert res.projected_stockout_date is None
    assert res.projected_stock_30d == 200.0
    assert res.demand_trend == "stable"
    assert res.risk_category == "SAFE"


def test_missing_history_handled_safely_and_partial_history_not_diluted():
    as_of = date(2026, 12, 7)
    _, _, inv = _make_pair(quantity_on_hand=200, safety_stock=30, minimum_stock=60)

    empty_res = evaluate_inventory_prediction(
        inventory=inv,
        batches=[],
        consumption_records=[],
        shipments=[],
        as_of_date=as_of,
        settings=_default_settings(),
    )
    assert empty_res.forecast_daily_demand == 0.0
    assert empty_res.demand_trend == "no_history"
    assert empty_res.history_days_count == 0
    assert empty_res.risk_category == "SAFE"

    # Partial 10-day history at constant 10/day should yield 10.0 across windows, not 10/90
    partial_history = _make_history(as_of, [10] * 10)
    partial_res = evaluate_inventory_prediction(
        inventory=inv,
        batches=[],
        consumption_records=partial_history,
        shipments=[],
        as_of_date=as_of,
        settings=_default_settings(),
    )
    assert partial_res.avg_7d_consumption == 10.0
    assert partial_res.avg_30d_consumption == 10.0
    assert partial_res.avg_90d_consumption == 10.0
    assert partial_res.forecast_daily_demand == 10.0


def test_rising_demand_manual_verification():
    as_of = date(2026, 12, 7)
    _, _, inv = _make_pair(quantity_on_hand=500, safety_stock=50, minimum_stock=100)
    # 83 days at 10/day followed by 7 days at 40/day
    history = _make_history(as_of, ([10] * 83) + ([40] * 7))

    res = evaluate_inventory_prediction(
        inventory=inv,
        batches=[],
        consumption_records=history,
        shipments=[],
        as_of_date=as_of,
        settings=_default_settings(),
    )

    expected_avg_7 = 40.0
    expected_avg_30 = round((23 * 10 + 7 * 40) / 30, 2)  # 17.0
    expected_avg_90 = round((83 * 10 + 7 * 40) / 90, 2)  # 12.33
    expected_wma = round(0.50 * 40.0 + 0.35 * (510 / 30) + 0.15 * (1110 / 90), 2)  # 27.80

    assert res.avg_7d_consumption == expected_avg_7
    assert res.avg_30d_consumption == expected_avg_30
    assert res.avg_90d_consumption == expected_avg_90
    assert res.forecast_daily_demand == expected_wma
    assert res.demand_trend == "rising"
    assert res.demand_trend_pct > 10.0


def test_falling_demand_manual_verification():
    as_of = date(2026, 12, 7)
    _, _, inv = _make_pair(quantity_on_hand=500, safety_stock=50, minimum_stock=100)
    # 83 days at 40/day followed by 7 days at 10/day
    history = _make_history(as_of, ([40] * 83) + ([10] * 7))

    res = evaluate_inventory_prediction(
        inventory=inv,
        batches=[],
        consumption_records=history,
        shipments=[],
        as_of_date=as_of,
        settings=_default_settings(),
    )

    expected_avg_7 = 10.0
    expected_avg_30 = round((23 * 40 + 7 * 10) / 30, 2)  # 33.0
    expected_avg_90 = round((83 * 40 + 7 * 10) / 90, 2)  # 37.67
    expected_wma = round(0.50 * 10.0 + 0.35 * (990 / 30) + 0.15 * (3390 / 90), 2)  # 22.20

    assert res.avg_7d_consumption == expected_avg_7
    assert res.avg_30d_consumption == expected_avg_30
    assert res.avg_90d_consumption == expected_avg_90
    assert res.forecast_daily_demand == expected_wma
    assert res.demand_trend == "falling"
    assert res.demand_trend_pct < -10.0


def test_shipment_arriving_before_predicted_stockout():
    as_of = date(2026, 12, 7)
    # 100 units, 20/day -> unreplenished stockout in 5 days
    # Shipment of +200 arrives on Day 3 (before Day 5 stockout)
    _, _, inv = _make_pair(quantity_on_hand=100, safety_stock=20, minimum_stock=40)
    history = _make_history(as_of, [20] * 90)
    shipment = IncomingShipment(
        id=10,
        facility_id=1,
        medicine_id=1,
        purchase_order_number="PO-EARLY",
        supplier_name="Supplier A",
        quantity=200,
        order_date=as_of - timedelta(days=2),
        expected_delivery_date=as_of + timedelta(days=3),
        status="in_transit",
    )

    res = evaluate_inventory_prediction(
        inventory=inv,
        batches=[],
        consumption_records=history,
        shipments=[shipment],
        as_of_date=as_of,
        settings=_default_settings(),
    )

    # Verify shipment is NOT added on Days 1 or 2, IS added on Day 3:
    by_day = {pt.day_offset: pt.projected_stock for pt in res.projection_timeline}
    assert by_day[1] == 80.0
    assert by_day[2] == 60.0
    assert by_day[3] == 240.0  # 60 + 200 - 20
    assert res.projected_stock_7d == 160.0
    assert res.projected_stock_15d == 0.0
    assert res.projected_days_until_stockout == 15
    assert res.projected_stockout_date == as_of + timedelta(days=15)
    assert res.next_shipment is not None
    assert res.next_shipment.arrives_before_stockout is True


def test_shipment_arriving_after_predicted_stockout():
    as_of = date(2026, 12, 7)
    # 100 units, 20/day -> stockout on Day 5
    # Shipment of +200 arrives on Day 8 (AFTER Day 5 stockout)
    _, _, inv = _make_pair(quantity_on_hand=100, safety_stock=20, minimum_stock=40)
    history = _make_history(as_of, [20] * 90)
    shipment = IncomingShipment(
        id=11,
        facility_id=1,
        medicine_id=1,
        purchase_order_number="PO-LATE",
        supplier_name="Supplier B",
        quantity=200,
        order_date=as_of - timedelta(days=2),
        expected_delivery_date=as_of + timedelta(days=8),
        status="delayed",
    )

    res = evaluate_inventory_prediction(
        inventory=inv,
        batches=[],
        consumption_records=history,
        shipments=[shipment],
        as_of_date=as_of,
        settings=_default_settings(),
    )

    by_day = {pt.day_offset: pt.projected_stock for pt in res.projection_timeline}
    assert by_day[5] == 0.0
    assert res.projected_stock_7d == 0.0  # Never added Day 8 shipment early
    assert by_day[8] == 180.0  # 0 + 200 - 20
    assert res.projected_stock_15d == 40.0
    assert res.projected_days_until_stockout == 5
    assert res.projected_stockout_date == as_of + timedelta(days=5)
    assert res.next_shipment is not None
    assert res.next_shipment.arrives_before_stockout is False
    assert res.risk_category == "CRITICAL"


def test_below_safety_stock_and_high_medium_safe_classifications():
    as_of = date(2026, 12, 7)
    history = _make_history(as_of, [5] * 90)  # 5/day

    # Below safety stock (40 <= 50) -> CRITICAL even if runway is 8 days
    _, _, inv_crit = _make_pair(quantity_on_hand=40, safety_stock=50, minimum_stock=100)
    assert (
        evaluate_inventory_prediction(inv_crit, [], history, [], as_of, _default_settings()).risk_category
        == "CRITICAL"
    )

    # 200 units, 5/day -> Day 30 = 50 (< min 100), never hits 0 -> HIGH
    _, _, inv_high = _make_pair(quantity_on_hand=200, safety_stock=30, minimum_stock=100)
    assert (
        evaluate_inventory_prediction(inv_high, [], history, [], as_of, _default_settings()).risk_category
        == "HIGH"
    )

    # 265 units, 5/day -> Day 30 = 115 (<= 100 * 1.25 = 125, >= 100) -> MEDIUM
    _, _, inv_med = _make_pair(quantity_on_hand=265, safety_stock=30, minimum_stock=100)
    assert (
        evaluate_inventory_prediction(inv_med, [], history, [], as_of, _default_settings()).risk_category
        == "MEDIUM"
    )

    # 400 units, 5/day -> Day 30 = 250 (> 125), stockout day 80 (> 45) -> SAFE
    _, _, inv_safe = _make_pair(quantity_on_hand=400, safety_stock=30, minimum_stock=100)
    assert (
        evaluate_inventory_prediction(inv_safe, [], history, [], as_of, _default_settings()).risk_category
        == "SAFE"
    )


def test_invalid_and_expired_batches_excluded_from_usable_stock():
    as_of = date(2026, 12, 7)
    # Recorded stock says 300, but 220 units are expired/quarantined -> usable is only 80!
    _, _, inv = _make_pair(quantity_on_hand=300, safety_stock=100, minimum_stock=150)
    history = _make_history(as_of, [10] * 90)
    batches = [
        MedicineBatch(
            id=1,
            facility_id=1,
            medicine_id=1,
            batch_number="VALID-1",
            quantity=80,
            manufacture_date=as_of - timedelta(days=60),
            expiry_date=as_of + timedelta(days=90),
            supplier_name="S1",
            status="active",
        ),
        MedicineBatch(
            id=2,
            facility_id=1,
            medicine_id=1,
            batch_number="EXPIRED-BY-DATE",
            quantity=120,
            manufacture_date=as_of - timedelta(days=200),
            expiry_date=as_of - timedelta(days=1),
            supplier_name="S1",
            status="active",
        ),
        MedicineBatch(
            id=3,
            facility_id=1,
            medicine_id=1,
            batch_number="QUARANTINED-LOT",
            quantity=100,
            manufacture_date=as_of - timedelta(days=30),
            expiry_date=as_of + timedelta(days=150),
            supplier_name="S1",
            status="quarantined",
        ),
    ]

    res = evaluate_inventory_prediction(
        inventory=inv,
        batches=batches,
        consumption_records=history,
        shipments=[],
        as_of_date=as_of,
        settings=_default_settings(),
    )

    assert res.recorded_stock == 300
    assert res.current_stock == 80
    assert res.excluded_unusable_stock == 220
    assert res.days_of_stock_remaining == 8.0
    assert res.risk_category == "CRITICAL"


@pytest.fixture()
def api_client():
    """Provide an isolated SQLite test database wired into FastAPI TestClient."""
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
            code="FAC-1",
            name="Alpha Clinic",
            facility_type="Clinic",
            city="Metro",
            region="Central",
            bed_capacity=100,
        )
        med = Medicine(
            sku="MED-1",
            name="Ceftriaxone 1g",
            generic_name="Ceftriaxone",
            category="Antibiotic",
            unit="vials",
            storage_temp="15-25°C",
            unit_cost=12.0,
            is_critical=True,
        )
        db.add_all([fac, med])
        db.flush()

        inv = Inventory(
            facility_id=fac.id,
            medicine_id=med.id,
            quantity_on_hand=30,
            minimum_stock=80,
            safety_stock=40,
            reorder_point=100,
            max_capacity=400,
        )
        db.add(inv)
        db.add(
            MedicineBatch(
                facility_id=fac.id,
                medicine_id=med.id,
                batch_number="B-100",
                quantity=30,
                manufacture_date=today - timedelta(days=60),
                expiry_date=today + timedelta(days=120),
                supplier_name="MedCore",
                status="active",
            )
        )
        for d in range(30):
            db.add(
                ConsumptionHistory(
                    facility_id=fac.id,
                    medicine_id=med.id,
                    date=today - timedelta(days=d),
                    quantity_consumed=10,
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


def test_prediction_api_endpoints(api_client: TestClient):
    list_res = api_client.get("/api/v1/predictions?risk=CRITICAL")
    assert list_res.status_code == 200
    items = list_res.json()
    assert len(items) == 1
    assert items[0]["facility_code"] == "FAC-1"
    assert items[0]["risk_category"] == "CRITICAL"

    summary_res = api_client.get("/api/v1/predictions/summary")
    assert summary_res.status_code == 200
    summary = summary_res.json()
    assert summary["total_evaluated"] == 1
    assert summary["critical_count"] == 1

    inv_id = items[0]["inventory_id"]
    detail_res = api_client.get(f"/api/v1/predictions/{inv_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert len(detail["projection_timeline"]) == 31
    assert len(detail["consumption_history_90d"]) == 30

    missing_res = api_client.get("/api/v1/predictions/99999")
    assert missing_res.status_code == 404
