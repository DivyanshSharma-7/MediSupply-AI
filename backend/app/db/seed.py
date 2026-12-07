"""Repeatable database seed script for MediSupply AI.

Run from backend/:
    python -m app.db.seed
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import numpy as np
from sqlalchemy import delete

from app.db.database import SessionLocal, init_db
from app.db.models import (
    ConsumptionHistory,
    HealthcareFacility,
    IncomingShipment,
    Inventory,
    Medicine,
    MedicineBatch,
    SystemMetadata,
    TransferHistory,
    TransferProposal,
)

FACILITIES_DATA = [
    {
        "code": "FAC-A",
        "name": "Metro General Hospital (Facility A)",
        "facility_type": "Tertiary Trauma & ICU",
        "city": "Metro City",
        "region": "Central Metro",
        "bed_capacity": 650,
        "latitude": 37.7749,
        "longitude": -122.4194,
        "contact_email": "pharmacy.metro@medisupply.local",
    },
    {
        "code": "FAC-B",
        "name": "Northside Regional Medical Center (Facility B)",
        "facility_type": "Regional Supply Hub",
        "city": "Northside",
        "region": "Northern District",
        "bed_capacity": 480,
        "latitude": 37.8715,
        "longitude": -122.2730,
        "contact_email": "logistics.northside@medisupply.local",
    },
    {
        "code": "FAC-C",
        "name": "Valley Community Clinic (Facility C)",
        "facility_type": "Outpatient & Urgent Care",
        "city": "Oak Valley",
        "region": "Eastern Valley",
        "bed_capacity": 120,
        "latitude": 37.6879,
        "longitude": -121.7680,
        "contact_email": "dispensary.valley@medisupply.local",
    },
    {
        "code": "FAC-D",
        "name": "Harbor Specialty Hospital (Facility D)",
        "facility_type": "Surgical & Oncology Center",
        "city": "West Harbor",
        "region": "Coastal District",
        "bed_capacity": 310,
        "latitude": 37.5485,
        "longitude": -122.3120,
        "contact_email": "rx.harbor@medisupply.local",
    },
]

MEDICINES_DATA = [
    {
        "sku": "MED-001",
        "name": "Amoxicillin-Clavulanate 1.2g IV",
        "generic_name": "Amoxicillin / Clavulanic Acid",
        "category": "Antibiotic",
        "unit": "vials",
        "storage_temp": "15-25°C Ambient",
        "unit_cost": 14.50,
        "is_critical": True,
        "base_daily": 16,
    },
    {
        "sku": "MED-002",
        "name": "Ceftriaxone 1g IV",
        "generic_name": "Ceftriaxone Sodium",
        "category": "Antibiotic",
        "unit": "vials",
        "storage_temp": "15-25°C Ambient",
        "unit_cost": 11.20,
        "is_critical": True,
        "base_daily": 18,
    },
    {
        "sku": "MED-003",
        "name": "Insulin Glargine 100U/mL",
        "generic_name": "Insulin Glargine",
        "category": "Endocrine",
        "unit": "pens",
        "storage_temp": "2-8°C Cold Chain",
        "unit_cost": 32.00,
        "is_critical": True,
        "base_daily": 12,
    },
    {
        "sku": "MED-004",
        "name": "Epinephrine 1mg/mL",
        "generic_name": "Epinephrine Hydrochloride",
        "category": "Emergency",
        "unit": "ampoules",
        "storage_temp": "15-25°C Protected",
        "unit_cost": 6.80,
        "is_critical": True,
        "base_daily": 10,
    },
    {
        "sku": "MED-005",
        "name": "Paracetamol 500mg",
        "generic_name": "Acetaminophen",
        "category": "Analgesic",
        "unit": "tablets",
        "storage_temp": "15-25°C Ambient",
        "unit_cost": 0.15,
        "is_critical": False,
        "base_daily": 110,
    },
    {
        "sku": "MED-006",
        "name": "Morphine Sulfate 10mg/mL",
        "generic_name": "Morphine Sulfate",
        "category": "Analgesic",
        "unit": "ampoules",
        "storage_temp": "15-25°C Controlled",
        "unit_cost": 9.40,
        "is_critical": True,
        "base_daily": 9,
    },
    {
        "sku": "MED-007",
        "name": "Salbutamol 100mcg Inhaler",
        "generic_name": "Albuterol Sulfate",
        "category": "Respiratory",
        "unit": "inhalers",
        "storage_temp": "15-25°C Ambient",
        "unit_cost": 7.50,
        "is_critical": True,
        "base_daily": 14,
    },
    {
        "sku": "MED-008",
        "name": "Enoxaparin 40mg/0.4mL",
        "generic_name": "Enoxaparin Sodium",
        "category": "Anticoagulant",
        "unit": "syringes",
        "storage_temp": "15-25°C Ambient",
        "unit_cost": 16.25,
        "is_critical": True,
        "base_daily": 15,
    },
    {
        "sku": "MED-009",
        "name": "Atorvastatin 20mg",
        "generic_name": "Atorvastatin Calcium",
        "category": "Cardiovascular",
        "unit": "tablets",
        "storage_temp": "15-25°C Ambient",
        "unit_cost": 0.42,
        "is_critical": False,
        "base_daily": 65,
    },
    {
        "sku": "MED-010",
        "name": "Metoprolol Tartrate 50mg",
        "generic_name": "Metoprolol Tartrate",
        "category": "Cardiovascular",
        "unit": "tablets",
        "storage_temp": "15-25°C Ambient",
        "unit_cost": 0.35,
        "is_critical": False,
        "base_daily": 55,
    },
    {
        "sku": "MED-011",
        "name": "0.9% Sodium Chloride 500mL",
        "generic_name": "Normal Saline IV",
        "category": "IV Fluid",
        "unit": "bags",
        "storage_temp": "15-25°C Ambient",
        "unit_cost": 2.80,
        "is_critical": True,
        "base_daily": 48,
    },
    {
        "sku": "MED-012",
        "name": "Ringer's Lactate 1000mL",
        "generic_name": "Compound Sodium Lactate",
        "category": "IV Fluid",
        "unit": "bags",
        "storage_temp": "15-25°C Ambient",
        "unit_cost": 3.40,
        "is_critical": True,
        "base_daily": 36,
    },
    {
        "sku": "MED-013",
        "name": "Omeprazole 40mg IV",
        "generic_name": "Omeprazole Sodium",
        "category": "Gastrointestinal",
        "unit": "vials",
        "storage_temp": "15-25°C Ambient",
        "unit_cost": 8.10,
        "is_critical": False,
        "base_daily": 20,
    },
    {
        "sku": "MED-014",
        "name": "Vancomycin 1g IV",
        "generic_name": "Vancomycin Hydrochloride",
        "category": "Antibiotic",
        "unit": "vials",
        "storage_temp": "2-8°C / Reconstitute",
        "unit_cost": 24.75,
        "is_critical": True,
        "base_daily": 11,
    },
    {
        "sku": "MED-015",
        "name": "Furosemide 20mg/2mL",
        "generic_name": "Furosemide",
        "category": "Cardiovascular",
        "unit": "ampoules",
        "storage_temp": "15-25°C Protected",
        "unit_cost": 2.10,
        "is_critical": False,
        "base_daily": 22,
    },
    {
        "sku": "MED-016",
        "name": "Azithromycin 500mg",
        "generic_name": "Azithromycin Dihydrate",
        "category": "Antibiotic",
        "unit": "tablets",
        "storage_temp": "15-25°C Ambient",
        "unit_cost": 1.85,
        "is_critical": False,
        "base_daily": 30,
    },
]

SUPPLIERS = [
    "MedCore Pharma Distribution",
    "BioHealth Logistics Group",
    "Apex Clinical Supply Co.",
    "Nordic ColdChain Therapeutics",
]


def _facility_scale(code: str) -> float:
    return {
        "FAC-A": 1.65,
        "FAC-B": 1.05,
        "FAC-C": 0.45,
        "FAC-D": 1.15,
    }[code]


def _generate_daily_consumption(
    rng: np.random.Generator,
    facility_code: str,
    medicine_sku: str,
    base_daily: int,
    day_index: int,
    target_date: date,
) -> tuple[int, int, str | None]:
    """Generate realistic daily consumption patterns by facility type."""
    scale = _facility_scale(facility_code)
    weekday = target_date.weekday()  # 0=Mon .. 6=Sun

    if facility_code == "FAC-A":
        # Continuous 24/7 tertiary trauma hospital with acute recent surge on MED-001
        admissions = int(rng.integers(58, 86))
        if medicine_sku == "MED-001":
            # Recent 15-day ward infection surge drives high demand and stock depletion
            mean = 24.0 if day_index < 75 else 42.0
        else:
            mean = base_daily * scale * (1.06 if weekday < 5 else 0.94)
        qty = max(1, int(round(rng.normal(mean, max(1.5, mean * 0.14)))))
        note = "Acute ICU surge" if (medicine_sku == "MED-001" and day_index >= 75) else None
        return qty, admissions, note

    if facility_code == "FAC-B":
        # Regional hub: steady moderate dispensing with low volatility
        admissions = int(rng.integers(32, 48))
        if medicine_sku == "MED-001":
            mean = 14.0
        else:
            mean = base_daily * scale * 0.85
        qty = max(1, int(round(rng.normal(mean, max(1.0, mean * 0.10)))))
        return qty, admissions, None

    if facility_code == "FAC-C":
        # Outpatient clinic: strong weekday cycle, minimal weekend activity, mid-quarter flu wave
        if weekday >= 5:
            admissions = int(rng.integers(2, 8))
            mean = max(0.5, base_daily * 0.08)
            qty = max(0, int(rng.poisson(mean)))
            return qty, admissions, "Weekend reduced clinic hours"
        admissions = int(rng.integers(24, 42))
        seasonal_boost = 1.45 if (35 <= day_index <= 58 and medicine_sku in {"MED-001", "MED-007", "MED-016"}) else 1.0
        mean = base_daily * scale * seasonal_boost * (1.18 if weekday in {0, 2} else 0.95)
        qty = max(1, int(round(rng.normal(mean, max(1.0, mean * 0.18)))))
        note = "Seasonal outpatient spike" if seasonal_boost > 1.0 else None
        return qty, admissions, note

    # FAC-D: Surgical & Oncology center with Tue-Thu scheduled procedure peaks
    surgical_peak = 1.32 if weekday in {1, 2, 3} else (0.55 if weekday >= 5 else 0.95)
    admissions = int(rng.integers(22, 44) if weekday < 5 else rng.integers(10, 18))
    mean = base_daily * scale * surgical_peak
    qty = max(0, int(round(rng.normal(mean, max(1.2, mean * 0.15)))))
    return qty, admissions, None


def _build_batches_for_item(
    rng: np.random.Generator,
    facility: HealthcareFacility,
    medicine: Medicine,
    minimum_stock: int,
    safety_stock: int,
    today: date,
) -> tuple[int, list[dict]]:
    """Create explicit scenario batches and varied multi-batch expiry profiles."""
    supplier = SUPPLIERS[(facility.id + medicine.id) % len(SUPPLIERS)]
    prefix = f"{facility.code.replace('-', '')}-{medicine.sku.replace('-', '')}"

    # Scenario 1: Facility A critically low on Medicine X (MED-001)
    if facility.code == "FAC-A" and medicine.sku == "MED-001":
        batches = [
            {
                "batch_number": f"{prefix}-B01",
                "quantity": 48,
                "manufacture_date": today - timedelta(days=95),
                "expiry_date": today + timedelta(days=125),
                "supplier_name": supplier,
                "status": "active",
            }
        ]
        return 48, batches

    # Scenario 2: Facility B surplus Medicine X (MED-001) with batches approaching expiry
    if facility.code == "FAC-B" and medicine.sku == "MED-001":
        batches = [
            {
                "batch_number": f"{prefix}-EXP1",
                "quantity": 240,
                "manufacture_date": today - timedelta(days=345),
                "expiry_date": today + timedelta(days=12),
                "supplier_name": supplier,
                "status": "near_expiry",
            },
            {
                "batch_number": f"{prefix}-EXP2",
                "quantity": 180,
                "manufacture_date": today - timedelta(days=320),
                "expiry_date": today + timedelta(days=24),
                "supplier_name": supplier,
                "status": "near_expiry",
            },
            {
                "batch_number": f"{prefix}-ACT3",
                "quantity": 520,
                "manufacture_date": today - timedelta(days=75),
                "expiry_date": today + timedelta(days=210),
                "supplier_name": supplier,
                "status": "active",
            },
        ]
        return 940, batches

    # Additional realistic scenarios across other facilities & medicines
    if facility.code == "FAC-A" and medicine.sku == "MED-004":
        # Low emergency Epinephrine at Facility A (below safety stock)
        batches = [
            {
                "batch_number": f"{prefix}-B01",
                "quantity": 45,
                "manufacture_date": today - timedelta(days=140),
                "expiry_date": today + timedelta(days=110),
                "supplier_name": supplier,
                "status": "active",
            },
            {
                "batch_number": f"{prefix}-B02",
                "quantity": 35,
                "manufacture_date": today - timedelta(days=60),
                "expiry_date": today + timedelta(days=240),
                "supplier_name": supplier,
                "status": "active",
            },
        ]
        return 80, batches

    if facility.code == "FAC-B" and medicine.sku in {"MED-003", "MED-008"}:
        # Surplus + near-expiry cold chain / anticoagulant batches at Facility B
        q1 = int(minimum_stock * 0.85)
        q2 = int(minimum_stock * 1.95)
        batches = [
            {
                "batch_number": f"{prefix}-EXP1",
                "quantity": q1,
                "manufacture_date": today - timedelta(days=330),
                "expiry_date": today + timedelta(days=18),
                "supplier_name": supplier,
                "status": "near_expiry",
            },
            {
                "batch_number": f"{prefix}-ACT2",
                "quantity": q2,
                "manufacture_date": today - timedelta(days=50),
                "expiry_date": today + timedelta(days=260),
                "supplier_name": supplier,
                "status": "active",
            },
        ]
        return q1 + q2, batches

    if facility.code == "FAC-C" and medicine.sku == "MED-007":
        # Valley Clinic running low on Salbutamol after seasonal spike
        q1 = max(12, int(safety_stock * 1.15))
        batches = [
            {
                "batch_number": f"{prefix}-B01",
                "quantity": q1,
                "manufacture_date": today - timedelta(days=120),
                "expiry_date": today + timedelta(days=165),
                "supplier_name": supplier,
                "status": "active",
            }
        ]
        return q1, batches

    if facility.code == "FAC-D" and medicine.sku == "MED-014":
        # Harbor Specialty has a near-expiry batch of Vancomycin
        q1 = int(minimum_stock * 0.45)
        q2 = int(minimum_stock * 1.10)
        batches = [
            {
                "batch_number": f"{prefix}-EXP1",
                "quantity": q1,
                "manufacture_date": today - timedelta(days=310),
                "expiry_date": today + timedelta(days=27),
                "supplier_name": supplier,
                "status": "near_expiry",
            },
            {
                "batch_number": f"{prefix}-ACT2",
                "quantity": q2,
                "manufacture_date": today - timedelta(days=45),
                "expiry_date": today + timedelta(days=285),
                "supplier_name": supplier,
                "status": "active",
            },
        ]
        return q1 + q2, batches

    if facility.code == "FAC-D" and medicine.sku == "MED-015":
        # Imminent 5-day expiry batch at Harbor Specialty (0-7d window)
        q1 = 160
        q2 = int(minimum_stock * 2.10)
        batches = [
            {
                "batch_number": f"{prefix}-CRIT1",
                "quantity": q1,
                "manufacture_date": today - timedelta(days=350),
                "expiry_date": today + timedelta(days=5),
                "supplier_name": supplier,
                "status": "near_expiry",
            },
            {
                "batch_number": f"{prefix}-ACT2",
                "quantity": q2,
                "manufacture_date": today - timedelta(days=30),
                "expiry_date": today + timedelta(days=240),
                "supplier_name": supplier,
                "status": "active",
            },
        ]
        return q1 + q2, batches

    if facility.code == "FAC-C" and medicine.sku == "MED-016":
        # Expired batch excluded from usable stock alongside healthy active stock
        q_act = int(minimum_stock * 2.40)
        batches = [
            {
                "batch_number": f"{prefix}-EXP0",
                "quantity": 40,
                "manufacture_date": today - timedelta(days=370),
                "expiry_date": today - timedelta(days=4),
                "supplier_name": supplier,
                "status": "expired",
            },
            {
                "batch_number": f"{prefix}-ACT1",
                "quantity": q_act,
                "manufacture_date": today - timedelta(days=65),
                "expiry_date": today + timedelta(days=210),
                "supplier_name": supplier,
                "status": "active",
            },
        ]
        return q_act, batches

    if facility.code == "FAC-D" and medicine.sku == "MED-013":
        # Quarantined batch excluded from usable stock alongside healthy active stock
        q_act = int(minimum_stock * 2.30)
        batches = [
            {
                "batch_number": f"{prefix}-QA1",
                "quantity": 35,
                "manufacture_date": today - timedelta(days=120),
                "expiry_date": today + timedelta(days=40),
                "supplier_name": supplier,
                "status": "quarantined",
            },
            {
                "batch_number": f"{prefix}-ACT2",
                "quantity": q_act,
                "manufacture_date": today - timedelta(days=40),
                "expiry_date": today + timedelta(days=250),
                "supplier_name": supplier,
                "status": "active",
            },
        ]
        return q_act, batches

    # Standard healthy multi-batch profile (2-3 batches with staggered expiry dates)
    multiplier = float(rng.uniform(2.25, 4.45))
    total_qty = max(minimum_stock + 10, int(round(minimum_stock * multiplier)))
    b1_qty = int(round(total_qty * 0.25))
    b2_qty = int(round(total_qty * 0.40))
    b3_qty = total_qty - b1_qty - b2_qty

    batches = [
        {
            "batch_number": f"{prefix}-B01",
            "quantity": b1_qty,
            "manufacture_date": today - timedelta(days=int(rng.integers(150, 240))),
            "expiry_date": today + timedelta(days=int(rng.integers(55, 110))),
            "supplier_name": supplier,
            "status": "active",
        },
        {
            "batch_number": f"{prefix}-B02",
            "quantity": b2_qty,
            "manufacture_date": today - timedelta(days=int(rng.integers(60, 140))),
            "expiry_date": today + timedelta(days=int(rng.integers(140, 260))),
            "supplier_name": supplier,
            "status": "active",
        },
        {
            "batch_number": f"{prefix}-B03",
            "quantity": b3_qty,
            "manufacture_date": today - timedelta(days=int(rng.integers(15, 55))),
            "expiry_date": today + timedelta(days=int(rng.integers(290, 460))),
            "supplier_name": supplier,
            "status": "active",
        },
    ]
    return total_qty, batches


def seed_database() -> dict[str, int]:
    """Reset and deterministically seed all MediSupply AI tables."""
    init_db()
    rng = np.random.default_rng(42)
    today = date.today()

    with SessionLocal() as db:
        # Clear tables in dependency order for repeatable seeding
        db.execute(delete(TransferHistory))
        db.execute(delete(TransferProposal))
        db.execute(delete(IncomingShipment))
        db.execute(delete(ConsumptionHistory))
        db.execute(delete(MedicineBatch))
        db.execute(delete(Inventory))
        db.execute(delete(Medicine))
        db.execute(delete(HealthcareFacility))
        db.flush()

        # 1. Seed Healthcare Facilities
        facilities: dict[str, HealthcareFacility] = {}
        for fac_data in FACILITIES_DATA:
            facility = HealthcareFacility(**fac_data)
            db.add(facility)
            facilities[fac_data["code"]] = facility
        db.flush()

        # 2. Seed Medicines
        medicines: dict[str, Medicine] = {}
        med_base_daily: dict[str, int] = {}
        for med_data in MEDICINES_DATA:
            base_daily = med_data["base_daily"]
            payload = {k: v for k, v in med_data.items() if k != "base_daily"}
            medicine = Medicine(**payload)
            db.add(medicine)
            medicines[med_data["sku"]] = medicine
            med_base_daily[med_data["sku"]] = base_daily
        db.flush()

        # 3. Seed Inventory, MedicineBatch, and 90-day ConsumptionHistory
        inventory_count = 0
        batch_count = 0
        consumption_records: list[ConsumptionHistory] = []
        near_expiry_batch_ref: MedicineBatch | None = None

        for fac_code, facility in facilities.items():
            scale = _facility_scale(fac_code)
            for sku, medicine in medicines.items():
                base_daily = med_base_daily[sku]

                # Scenario-aligned stock thresholds (safety_stock <= minimum_stock <= max_capacity)
                if fac_code == "FAC-A" and sku == "MED-001":
                    safety_stock, minimum_stock, reorder_point, max_capacity = 150, 300, 380, 1200
                elif fac_code == "FAC-B" and sku == "MED-001":
                    safety_stock, minimum_stock, reorder_point, max_capacity = 110, 220, 280, 1400
                elif fac_code == "FAC-C" and sku == "MED-001":
                    safety_stock, minimum_stock, reorder_point, max_capacity = 35, 70, 95, 360
                else:
                    est_daily = max(2, int(round(base_daily * scale)))
                    safety_stock = est_daily * 5
                    minimum_stock = est_daily * 10
                    reorder_point = est_daily * 14
                    max_capacity = est_daily * 55

                qty_on_hand, batch_dicts = _build_batches_for_item(
                    rng=rng,
                    facility=facility,
                    medicine=medicine,
                    minimum_stock=minimum_stock,
                    safety_stock=safety_stock,
                    today=today,
                )

                inventory = Inventory(
                    facility_id=facility.id,
                    medicine_id=medicine.id,
                    quantity_on_hand=qty_on_hand,
                    minimum_stock=minimum_stock,
                    safety_stock=safety_stock,
                    reorder_point=reorder_point,
                    max_capacity=max_capacity,
                )
                db.add(inventory)
                inventory_count += 1

                for b_dict in batch_dicts:
                    batch = MedicineBatch(
                        facility_id=facility.id,
                        medicine_id=medicine.id,
                        **b_dict,
                    )
                    db.add(batch)
                    batch_count += 1
                    if fac_code == "FAC-B" and sku == "MED-001" and b_dict["status"] == "near_expiry" and near_expiry_batch_ref is None:
                        near_expiry_batch_ref = batch

                # 90 days of daily consumption history
                for day_offset in range(89, -1, -1):
                    day_index = 89 - day_offset
                    record_date = today - timedelta(days=day_offset)
                    qty_consumed, admissions, notes = _generate_daily_consumption(
                        rng=rng,
                        facility_code=fac_code,
                        medicine_sku=sku,
                        base_daily=base_daily,
                        day_index=day_index,
                        target_date=record_date,
                    )
                    consumption_records.append(
                        ConsumptionHistory(
                            facility_id=facility.id,
                            medicine_id=medicine.id,
                            date=record_date,
                            quantity_consumed=qty_consumed,
                            patient_admissions=admissions,
                            notes=notes,
                        )
                    )

        db.flush()
        db.bulk_save_objects(consumption_records)

        # 4. Seed Incoming Shipments
        shipments_spec = [
            ("FAC-A", "MED-001", "PO-2026-1001", SUPPLIERS[0], 220, -5, 6, None, "delayed"),
            ("FAC-A", "MED-004", "PO-2026-1002", SUPPLIERS[1], 160, -2, 3, None, "in_transit"),
            ("FAC-A", "MED-011", "PO-2026-1003", SUPPLIERS[2], 400, -1, 4, None, "in_transit"),
            ("FAC-A", "MED-014", "PO-2026-1004", SUPPLIERS[3], 120, -8, -1, -1, "delivered"),
            ("FAC-B", "MED-002", "PO-2026-1005", SUPPLIERS[0], 300, -3, 5, None, "in_transit"),
            ("FAC-B", "MED-005", "PO-2026-1006", SUPPLIERS[2], 1200, -1, 7, None, "ordered"),
            ("FAC-B", "MED-012", "PO-2026-1007", SUPPLIERS[1], 350, -10, -2, -2, "delivered"),
            ("FAC-C", "MED-007", "PO-2026-1008", SUPPLIERS[2], 90, -2, 2, None, "in_transit"),
            ("FAC-C", "MED-016", "PO-2026-1009", SUPPLIERS[0], 180, -1, 5, None, "ordered"),
            ("FAC-C", "MED-003", "PO-2026-1010", SUPPLIERS[3], 45, -6, -1, -1, "delivered"),
            ("FAC-D", "MED-006", "PO-2026-1011", SUPPLIERS[1], 110, -3, 3, None, "in_transit"),
            ("FAC-D", "MED-008", "PO-2026-1012", SUPPLIERS[0], 180, -2, 4, None, "ordered"),
            ("FAC-D", "MED-011", "PO-2026-1013", SUPPLIERS[2], 320, -4, 1, None, "in_transit"),
            ("FAC-A", "MED-003", "PO-2026-1014", SUPPLIERS[3], 140, -1, 4, None, "ordered"),
        ]

        for fac_code, sku, po_num, supplier, qty, ord_off, exp_off, act_off, status in shipments_spec:
            db.add(
                IncomingShipment(
                    facility_id=facilities[fac_code].id,
                    medicine_id=medicines[sku].id,
                    purchase_order_number=po_num,
                    supplier_name=supplier,
                    quantity=qty,
                    order_date=today + timedelta(days=ord_off),
                    expected_delivery_date=today + timedelta(days=exp_off),
                    actual_delivery_date=(today + timedelta(days=act_off)) if act_off is not None else None,
                    status=status,
                )
            )

        # 5. Seed historical COMPLETED TransferProposal + TransferHistory record
        now_utc = datetime.now(timezone.utc)
        completed_proposal = TransferProposal(
            source_facility_id=facilities["FAC-B"].id,
            target_facility_id=facilities["FAC-C"].id,
            medicine_id=medicines["MED-002"].id,
            batch_id=None,
            proposed_quantity=40,
            approved_quantity=40,
            distance_km=61.0,
            estimated_transport_hours=5.11,
            priority_score=74.5,
            receiver_risk_before="HIGH",
            receiver_risk_after="SAFE",
            donor_stock_before=660,
            donor_stock_after=620,
            receiver_stock_before=110,
            receiver_stock_after=150,
            status="completed",
            reason="Historical routine inter-facility stock balancing record.",
            is_system_generated=False,
            approved_at=now_utc - timedelta(days=5),
            completed_at=now_utc - timedelta(days=4),
        )
        db.add(completed_proposal)
        db.flush()
        db.add(
            TransferHistory(
                proposal_id=completed_proposal.id,
                source_facility_id=facilities["FAC-B"].id,
                target_facility_id=facilities["FAC-C"].id,
                medicine_id=medicines["MED-002"].id,
                transferred_quantity=40,
                donor_stock_before=660,
                donor_stock_after=620,
                receiver_stock_before=110,
                receiver_stock_after=150,
                notes="Historical completed redistribution record.",
                completed_at=now_utc - timedelta(days=4),
            )
        )

        # Update metadata marker
        now_iso = datetime.now(timezone.utc).isoformat()
        for key, value in [("seed_version", "1.1.0"), ("last_seeded_at", now_iso)]:
            existing = db.get(SystemMetadata, key)
            if existing:
                existing.value = value
            else:
                db.add(SystemMetadata(key=key, value=value))

        db.commit()

    # Generate initial PENDING redistribution proposals using the engine (never mutates stock)
    from app.services.redistribution_engine import generate_redistribution_proposals

    with SessionLocal() as db:
        gen_res = generate_redistribution_proposals(db=db)
        generated_proposals_count = gen_res.generated_count

    return {
        "facilities": len(FACILITIES_DATA),
        "medicines": len(MEDICINES_DATA),
        "inventories": inventory_count,
        "batches": batch_count,
        "consumption_history": len(consumption_records),
        "incoming_shipments": len(shipments_spec),
        "transfer_proposals": 1 + generated_proposals_count,
    }


if __name__ == "__main__":
    summary = seed_database()
    print("MediSupply AI seed completed:", summary)
