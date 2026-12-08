from datetime import date, datetime, timedelta
import math
import random
from typing import Dict, List, Tuple

from sqlalchemy.orm import Session

import models

STAFF_SPECS = [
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


def _seed_departments_and_staff(db: Session) -> Tuple[List[int], Dict[int, str], List[int]]:
    """Seeds departments and clinicians if empty, returning all staff IDs, dept map, and active IDs."""
    if db.query(models.Staff).count() > 0:
        rows = (
            db.query(models.Staff, models.Department.name)
            .join(models.Department, models.Staff.department_id == models.Department.department_id)
            .all()
        )
        all_ids = [s.staff_id for s, _ in rows]
        dept_map = {s.staff_id: d_name for s, d_name in rows}
        active_ids = [s.staff_id for s, _ in rows if s.shift_status != "OFF_SHIFT"]
        return all_ids, dept_map, active_ids or all_ids

    dept_names = ["General OPD", "Dental", "Diagnostics", "Pharmacy"]
    dept_objs: Dict[str, int] = {}
    for name in dept_names:
        existing = db.query(models.Department).filter(models.Department.name == name).first()
        if existing:
            dept_objs[name] = existing.department_id
        else:
            dept = models.Department(name=name, description=f"{name} Clinical Unit")
            db.add(dept)
            db.flush()
            dept_objs[name] = dept.department_id

    all_ids, dept_map, active_ids = [], {}, []
    for idx, (fn, ln, role, dept, shift, status_val, cap) in enumerate(STAFF_SPECS, start=1):
        staff = models.Staff(
            department_id=dept_objs[dept],
            first_name=fn,
            last_name=ln,
            role=role,
            email=f"{fn.lower()}.{ln.lower()}.{idx}@checklife-synthetic.internal",
            shift=shift,
            shift_status=status_val,
            max_capacity=cap,
        )
        db.add(staff)
        db.flush()
        all_ids.append(staff.staff_id)
        dept_map[staff.staff_id] = dept
        if status_val != "OFF_SHIFT":
            active_ids.append(staff.staff_id)
    return all_ids, dept_map, active_ids


def _seed_patients(db: Session, rng: random.Random) -> List[int]:
    if db.query(models.Patient).count() > 0:
        return [row[0] for row in db.query(models.Patient.patient_id).all()]

    first_names = ["Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Riya", "Aadhya", "Ananya", "Diya"]
    last_names = ["Sharma", "Verma", "Patel", "Reddy", "Nair", "Iyer", "Khan", "Rao", "Das", "Joshi"]
    patient_ids: List[int] = []
    for idx in range(1, 201):
        dob = date(rng.randint(1960, 2005), rng.randint(1, 12), rng.randint(1, 28))
        pat = models.Patient(
            first_name=rng.choice(first_names),
            last_name=rng.choice(last_names),
            date_of_birth=dob,
            contact_number=f"+91-98{10000000 + idx:08d}",
        )
        db.add(pat)
        db.flush()
        patient_ids.append(pat.patient_id)
    return patient_ids


def _sample_historical_status(
    rng: random.Random,
    lead_days: int,
    prior_ns: int,
    sms_sent: bool,
    dow: int,
    hour: int,
) -> str:
    logit = (
        -3.25
        + 0.045 * lead_days
        + 0.65 * prior_ns
        - 1.15 * (1 if sms_sent else 0)
        + 0.35 * (1 if dow >= 5 else 0)
        + 0.25 * (1 if hour >= 16 else 0)
    )
    prob = 1.0 / (1.0 + math.exp(-logit))
    if rng.random() < prob:
        return "NO_SHOW"
    return "CANCELLED" if rng.random() < 0.08 else "COMPLETED"


def _seed_appointments(
    db: Session,
    rng: random.Random,
    patient_ids: List[int],
    all_staff_ids: List[int],
    active_staff_ids: List[int],
    dept_by_staff: Dict[int, str],
) -> List[int]:
    if db.query(models.Appointment).count() > 0:
        return [row[0] for row in db.query(models.Appointment.appointment_id).all()]

    today = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)
    appt_ids: List[int] = []

    # 60 days of historical appointments with smooth weekday seasonality
    for day_offset in range(59, -1, -1):
        cur_day = today - timedelta(days=day_offset)
        dow = cur_day.weekday()
        base_vol = 7 if dow >= 5 else 10
        daily_count = max(4, base_vol + rng.randint(-1, 2))
        for _ in range(daily_count):
            hour = rng.randint(8, 17)
            minute = rng.choice([0, 15, 30, 45])
            sched = cur_day.replace(hour=hour, minute=minute)
            sid = rng.choice(all_staff_ids)
            lead_days = rng.randint(1, 38)
            prior_ns = rng.choice([0, 0, 0, 1, 1, 2, 3, 4])
            sms_sent = rng.random() < 0.72
            status_val = _sample_historical_status(rng, lead_days, prior_ns, sms_sent, dow, hour)
            appt = models.Appointment(
                patient_id=rng.choice(patient_ids),
                staff_id=sid,
                scheduled_time=sched,
                status=status_val,
                department=dept_by_staff.get(sid, "General OPD"),
                lead_time_days=lead_days,
                prior_no_show_count=prior_ns,
                sms_reminder_sent=sms_sent,
            )
            db.add(appt)
            db.flush()
            appt_ids.append(appt.appointment_id)

    # 14 days of upcoming scheduled appointments assigned to active ON_DUTY / ON_CALL staff
    for day_offset in range(1, 15):
        cur_day = today + timedelta(days=day_offset)
        daily_sched = 6 if cur_day.weekday() >= 5 else 9
        for _ in range(daily_sched):
            hour = rng.randint(8, 17)
            minute = rng.choice([0, 15, 30, 45])
            sched = cur_day.replace(hour=hour, minute=minute)
            sid = rng.choice(active_staff_ids)
            appt = models.Appointment(
                patient_id=rng.choice(patient_ids),
                staff_id=sid,
                scheduled_time=sched,
                status="SCHEDULED",
                department=dept_by_staff.get(sid, "General OPD"),
                lead_time_days=rng.randint(1, 38),
                prior_no_show_count=rng.choice([0, 0, 0, 1, 1, 2, 3, 4]),
                sms_reminder_sent=rng.random() < 0.72,
            )
            db.add(appt)
            db.flush()
            appt_ids.append(appt.appointment_id)
    return appt_ids


def _seed_billing(
    db: Session,
    rng: random.Random,
    patient_ids: List[int],
    appt_ids: List[int],
) -> None:
    if db.query(models.Invoice).count() > 0:
        return

    now = datetime.now()
    inv_statuses = ["PAID", "PAID", "PAID", "ISSUED", "CANCELLED"]
    invoice_ids: List[int] = []
    for _ in range(420):
        issued = now - timedelta(days=rng.randint(0, 75))
        st = rng.choice(inv_statuses)
        inv = models.Invoice(
            patient_id=rng.choice(patient_ids),
            appointment_id=rng.choice(appt_ids) if appt_ids else None,
            amount=round(rng.uniform(50.0, 750.0), 2),
            status=st,
            issued_date=issued,
            paid_date=issued + timedelta(days=2) if st == "PAID" else None,
        )
        db.add(inv)
        db.flush()
        invoice_ids.append(inv.invoice_id)

    claim_statuses = ["APPROVED"] * 6 + ["PENDING"] * 2 + ["SUBMITTED", "REJECTED"]
    claim_codes = ["CONSULT-001", "LAB-DENTAL-02", "DIAG-PANEL-04", "PROC-BASIC-11"]
    for _ in range(260):
        sub_dt = now - timedelta(days=rng.randint(0, 75))
        st = rng.choice(claim_statuses)
        db.add(
            models.Claim(
                invoice_id=rng.choice(invoice_ids),
                claim_code=rng.choice(claim_codes),
                claim_amount=round(rng.uniform(40.0, 500.0), 2),
                status=st,
                submission_date=sub_dt,
                adjudicated_date=sub_dt + timedelta(days=5) if st in {"APPROVED", "REJECTED"} else None,
            )
        )


def _seed_vision_telemetry(
    db: Session,
    rng: random.Random,
    patient_ids: List[int],
) -> None:
    if db.query(models.Visit).count() > 0:
        return

    anchor_pat = patient_ids[0]
    today = datetime.now().replace(minute=0, second=0, microsecond=0)
    # 14 days (2 weeks) of multi-hour clinic telemetry snapshots
    for day_offset in range(13, -1, -1):
        day_base = (today - timedelta(days=day_offset)).replace(hour=8, minute=0)
        entries, exits = 0, 0
        for step in range(10):
            ts = day_base + timedelta(hours=step)
            is_peak = step in (2, 3, 4, 7, 8)
            entries += rng.randint(4, 9) if is_peak else rng.randint(2, 5)
            exits = min(entries, exits + rng.randint(2, 7))
            occ = max(1, min(18, (entries - exits) % 15 + (4 if is_peak else 1)))
            wait_s = round(rng.uniform(36.0, 56.0) if is_peak else rng.uniform(18.0, 38.0), 1)
            db.add(
                models.Visit(
                    patient_id=anchor_pat,
                    visit_date=ts,
                    reason_for_visit="VISION_AUTO_TELEMETRY",
                    notes=f"Entries:{entries} | Exits:{exits} | Occ:{occ} | AvgWait:{wait_s}s",
                )
            )


def _seed_audit_and_toggles(db: Session, rng: random.Random) -> None:
    if db.query(models.AuditLog).count() == 0:
        actors = [
            ("admin_user", "ADMIN"),
            ("clinician_user", "CLINICIAN"),
            ("staff_user", "RECEPTION"),
            ("vision_edge_node", "SERVICE_ACCOUNT"),
        ]
        actions = [
            ("AUTH_LOGIN_SUCCESS", "JWT Bearer token issued (200 OK)"),
            ("EXPORT_PATIENT_CSV", "Downloaded compliance patient directory CSV"),
            ("GENERATE_EXEC_PDF", "Compiled Executive SLA Audit PDF Brief"),
            ("VISION_TELEMETRY_SYNC", "Pushed YOLOv8 waiting room dwell-time snapshot"),
            ("INVOICE_STATUS_UPDATE", "Settled outpatient invoice payment"),
            ("CLAIM_ADJUDICATION_SYNC", "Reviewed batch insurance claim status"),
            ("UPDATE_APPOINTMENT", "Executed no-show outreach follow-up"),
        ]
        now = datetime.now()
        for idx in range(1, 41):
            actor, role = rng.choice(actors)
            action, detail = rng.choice(actions)
            ts = now - timedelta(hours=idx * rng.randint(3, 8))
            db.add(
                models.AuditLog(
                    event_id=f"AUD-SEED-{1000 + idx}",
                    timestamp=ts,
                    actor=actor,
                    role=role,
                    action=action,
                    ip_address=f"192.168.1.{rng.randint(10, 95)}",
                    details=detail,
                )
            )

    if db.query(models.OperationalToggle).count() == 0:
        defaults = [
            ("auto_overbook", True),
            ("sms_escalation", True),
            ("float_dispatch", False),
        ]
        for key, enabled in defaults:
            db.add(models.OperationalToggle(toggle_key=key, enabled=enabled, updated_by="system"))


def seed_database_if_empty(db: Session) -> None:
    """Idempotently populates synthetic 2-week updated data if core tables are empty."""
    rng = random.Random(42)
    all_staff, dept_by_staff, active_staff = _seed_departments_and_staff(db)
    patient_ids = _seed_patients(db, rng)
    appt_ids = _seed_appointments(db, rng, patient_ids, all_staff, active_staff, dept_by_staff)
    _seed_billing(db, rng, patient_ids, appt_ids)
    _seed_vision_telemetry(db, rng, patient_ids)
    _seed_audit_and_toggles(db, rng)
    db.commit()
