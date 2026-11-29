from datetime import date, datetime, timedelta
import random
from sqlalchemy.orm import Session

import models


def _seed_departments_and_staff(db: Session) -> None:
    if db.query(models.Department).count() > 0:
        return
    dept_names = ["General OPD", "Dental", "Diagnostics", "Pharmacy"]
    dept_objs = {}
    for name in dept_names:
        dept = models.Department(name=name, description=f"{name} Clinical Unit")
        db.add(dept)
        db.flush()
        dept_objs[name] = dept.department_id

    staff_specs = [
        ("Ayesha", "Rahman", "Senior Physician", "General OPD", "Morning", "ON_DUTY", 18),
        ("Vikram", "Rao", "General Practitioner", "General OPD", "Morning", "ON_DUTY", 18),
        ("Meera", "Nair", "General Practitioner", "General OPD", "Afternoon", "ON_DUTY", 18),
        ("Arjun", "Joshi", "Attending Physician", "General OPD", "Evening", "ON_CALL", 18),
        ("Sana", "Khan", "Chief Dental Surgeon", "Dental", "Morning", "ON_DUTY", 15),
        ("Rohan", "Verma", "Orthodontist", "Dental", "Afternoon", "ON_DUTY", 15),
        ("Priya", "Iyer", "Dental Hygienist", "Dental", "Evening", "OFF_SHIFT", 12),
        ("Kabir", "Patel", "Diagnostic Pathologist", "Diagnostics", "Morning", "ON_DUTY", 20),
        ("Diya", "Das", "Radiologist", "Diagnostics", "Afternoon", "ON_DUTY", 20),
        ("Vivaan", "Sharma", "Lab Specialist", "Diagnostics", "Evening", "ON_CALL", 18),
        ("Ananya", "Reddy", "Lead Clinical Pharmacist", "Pharmacy", "Morning", "ON_DUTY", 24),
        ("Aditya", "Menon", "Dispensing Pharmacist", "Pharmacy", "Afternoon", "ON_DUTY", 24),
    ]
    for fn, ln, role, dept, shift, status_val, cap in staff_specs:
        db.add(
            models.Staff(
                department_id=dept_objs[dept],
                first_name=fn,
                last_name=ln,
                role=role,
                email=f"{fn.lower()}.{ln.lower()}@checklife-synthetic.internal",
                shift=shift,
                shift_status=status_val,
                max_capacity=cap,
            )
        )
    db.flush()


def _seed_patients_and_appointments(db: Session, rng: random.Random) -> None:
    if db.query(models.Patient).count() > 0:
        return
    first_names = ["Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Riya", "Aadhya", "Ananya", "Diya"]
    last_names = ["Sharma", "Verma", "Patel", "Reddy", "Nair", "Iyer", "Khan", "Rao", "Das", "Joshi"]
    now = datetime.now()

    for idx in range(1, 201):
        dob = date(rng.randint(1960, 2005), rng.randint(1, 12), rng.randint(1, 28))
        db.add(
            models.Patient(
                first_name=rng.choice(first_names),
                last_name=rng.choice(last_names),
                date_of_birth=dob,
                contact_number=f"+91-98{10000000 + idx:08d}",
            )
        )
    db.flush()

    statuses = ["COMPLETED", "COMPLETED", "SCHEDULED", "NO_SHOW", "CANCELLED"]
    for idx in range(300):
        sched = now - timedelta(days=rng.randint(0, 40), hours=rng.randint(0, 8))
        db.add(
            models.Appointment(
                patient_id=rng.randint(1, 200),
                staff_id=rng.randint(1, 12),
                scheduled_time=sched,
                status=rng.choice(statuses),
            )
        )
    db.flush()


def _seed_billing_and_vision(db: Session, rng: random.Random) -> None:
    now = datetime.now()
    if db.query(models.Invoice).count() == 0:
        inv_statuses = ["PAID", "PAID", "PAID", "ISSUED", "CANCELLED"]
        for _ in range(400):
            issued = now - timedelta(days=rng.randint(0, 90))
            st = rng.choice(inv_statuses)
            db.add(
                models.Invoice(
                    patient_id=rng.randint(1, 200),
                    appointment_id=rng.randint(1, 300),
                    amount=round(rng.uniform(50.0, 750.0), 2),
                    status=st,
                    issued_date=issued,
                    paid_date=issued + timedelta(days=2) if st == "PAID" else None,
                )
            )
        db.flush()

        claim_statuses = ["APPROVED", "APPROVED", "PENDING", "SUBMITTED", "REJECTED"]
        claim_codes = ["CONSULT-001", "LAB-DENTAL-02", "DIAG-PANEL-04", "PROC-BASIC-11"]
        for _ in range(250):
            sub_dt = now - timedelta(days=rng.randint(0, 90))
            st = rng.choice(claim_statuses)
            db.add(
                models.Claim(
                    invoice_id=rng.randint(1, 400),
                    claim_code=rng.choice(claim_codes),
                    claim_amount=round(rng.uniform(40.0, 500.0), 2),
                    status=st,
                    submission_date=sub_dt,
                    adjudicated_date=sub_dt + timedelta(days=5) if st in {"APPROVED", "REJECTED"} else None,
                )
            )

    if db.query(models.Visit).count() == 0:
        entries, exits = 0, 0
        base_t = now - timedelta(hours=4)
        for i in range(18):
            entries += rng.randint(2, 5)
            exits = min(entries, exits + rng.randint(1, 4))
            occ = max(1, min(18, entries - exits))
            wait_s = round(rng.uniform(24.0, 72.0), 1)
            db.add(
                models.Visit(
                    patient_id=1,
                    visit_date=base_t + timedelta(minutes=i * 12),
                    reason_for_visit="VISION_AUTO_TELEMETRY",
                    notes=f"Entries:{entries} | Exits:{exits} | Occ:{occ} | AvgWait:{wait_s}s",
                )
            )


def seed_database_if_empty(db: Session) -> None:
    """Idempotently populates synthetic operational data if database tables are empty."""
    if db.query(models.Staff).count() > 0 and db.query(models.Patient).count() > 0:
        return
    rng = random.Random(42)
    _seed_departments_and_staff(db)
    _seed_patients_and_appointments(db, rng)
    _seed_billing_and_vision(db, rng)
    db.commit()
