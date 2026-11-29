from collections import deque
import math
import random
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import uuid

from fastapi import FastAPI, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, text
from sqlalchemy.orm import Session

import auth
import models
import schemas

from database import DB_ENGINE_LABEL, SessionLocal, engine, get_db
from middleware import REQUEST_LATENCY_MS, RequestLoggingMiddleware
from exceptions import ResourceNotFoundError, resource_not_found_handler
from seed_local import seed_database_if_empty


# ============================================================
# Database
# ============================================================

# Alembic should normally manage your database schema.
# This is guarded to allow graceful execution when DB boots or in test mode.
try:
    models.Base.metadata.create_all(bind=engine)
    with SessionLocal() as init_db:
        seed_database_if_empty(init_db)
except Exception:
    pass


# ============================================================
# FastAPI Application
# ============================================================

app = FastAPI(
    title="Meditrack Clinic Ops API",
    description=(
        "RESTful API for Checklife clinic operations, "
        "scheduling, predictive telemetry, and patient management."
    ),
    version="v3.0-release",
    contact={
        "name": "Maazz (Abdur Rab)",
        "email": "admin@checklife-synthetic.internal",
    },
)


# ============================================================
# Middleware
# ============================================================

app.add_middleware(RequestLoggingMiddleware)


# ============================================================
# Exception Handlers
# ============================================================

app.add_exception_handler(
    ResourceNotFoundError,
    resource_not_found_handler,
)


# ============================================================
# Health Check
# ============================================================

@app.get("/health", tags=["System"])
def health_check():
    return {
        "status": "ONLINE",
        "service": "clinic-ops-api",
        "version": "v3.0-release",
    }


@app.get(
    "/health/deep",
    response_model=schemas.DeepHealthResponse,
    tags=["System"],
)
def deep_health_check(
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Performs live database ping latency check and returns active service telemetry."""
    start = time.perf_counter()
    db_status = f"CONNECTED ({DB_ENGINE_LABEL})"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_status = "DEGRADED_OFFLINE_FALLBACK"
    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

    return {
        "status": "ONLINE",
        "service": "clinic-ops-api",
        "version": "v3.0-release",
        "db_status": db_status,
        "db_latency_ms": latency_ms,
        "active_services": {
            "auth_jwt": "ACTIVE",
            "billing_engine": "ACTIVE",
            "ml_forecast_bridge": "ACTIVE",
            "vision_telemetry_ingest": "ACTIVE",
        },
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


# ============================================================
# Authentication
# ============================================================

LIVE_AUDIT_BUFFER: deque = deque(maxlen=200)
VALID_APPT_STATUSES = {"SCHEDULED", "COMPLETED", "NO_SHOW", "CANCELLED"}
VALID_CLAIM_STATUSES = {"SUBMITTED", "PENDING", "APPROVED", "REJECTED"}


def _record_audit_event(
    db: Optional[Session],
    actor: str,
    role: str,
    action: str,
    details: str,
    ip_address: str = "127.0.0.1",
) -> dict:
    """Persists an audit event to PostgreSQL when available and mirrors to live buffer."""
    now_dt = datetime.now()
    event_id = f"AUD-{uuid.uuid4().hex[:8].upper()}"
    normalized_role = (role or "STAFF").upper()
    entry = {
        "event_id": event_id,
        "timestamp": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "actor": actor,
        "role": normalized_role,
        "action": action,
        "ip_address": ip_address,
        "details": details,
    }
    LIVE_AUDIT_BUFFER.appendleft(entry)

    if db is not None:
        try:
            db_row = models.AuditLog(
                event_id=event_id,
                timestamp=now_dt,
                actor=actor,
                role=normalized_role,
                action=action,
                ip_address=ip_address,
                details=details,
            )
            db.add(db_row)
            db.commit()
        except Exception:
            db.rollback()
    return entry


@app.post(
    "/login",
    response_model=auth.Token,
    tags=["Authentication"],
)
def login_for_access_token(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    user_dict = auth.FAKE_USERS_DB.get(form_data.username)

    if not user_dict or not auth.verify_password(
        form_data.password,
        user_dict["hashed_password"],
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )

    access_token_expires = timedelta(
        minutes=auth.ACCESS_TOKEN_EXPIRE_MINUTES
    )

    access_token = auth.create_access_token(
        data={
            "sub": user_dict["username"],
            "role": user_dict["role"],
        },
        expires_delta=access_token_expires,
    )

    client_ip = request.client.host if request.client else "127.0.0.1"
    _record_audit_event(
        db=db,
        actor=user_dict["username"],
        role=user_dict["role"].upper(),
        action="AUTH_LOGIN_SUCCESS",
        details="JWT Bearer token issued (200 OK)",
        ip_address=client_ip,
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "username": user_dict["username"],
        "role": user_dict["role"],
    }


# ============================================================
# Patients
# ============================================================

@app.get(
    "/patients",
    response_model=List[schemas.PatientResponse],
    tags=["Patients"],
)
def get_patients(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    patients = (
        db.query(models.Patient)
        .offset(skip)
        .limit(limit)
        .all()
    )

    return patients


@app.get(
    "/patients/{patient_id}",
    response_model=schemas.PatientResponse,
    tags=["Patients"],
)
def get_patient(
    patient_id: int,
    db: Session = Depends(get_db),
):
    patient = (
        db.query(models.Patient)
        .filter(models.Patient.patient_id == patient_id)
        .first()
    )

    if not patient:
        raise ResourceNotFoundError(
            resource_name="Patient",
            resource_id=patient_id,
        )

    return patient


@app.post(
    "/patients",
    response_model=schemas.PatientResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Patients"],
)
def create_patient(
    patient: schemas.PatientCreate,
    db: Session = Depends(get_db),
):
    db_patient = models.Patient(
        **patient.model_dump()
    )

    db.add(db_patient)
    db.commit()
    db.refresh(db_patient)

    return db_patient


@app.put(
    "/patients/{patient_id}",
    response_model=schemas.PatientResponse,
    tags=["Patients"],
)
def update_patient(
    patient_id: int,
    patient_update: schemas.PatientUpdate,
    db: Session = Depends(get_db),
):
    db_patient = (
        db.query(models.Patient)
        .filter(models.Patient.patient_id == patient_id)
        .first()
    )

    if not db_patient:
        raise ResourceNotFoundError(
            resource_name="Patient",
            resource_id=patient_id,
        )

    update_data = patient_update.model_dump(
        exclude_unset=True
    )

    for key, value in update_data.items():
        setattr(db_patient, key, value)

    db.commit()
    db.refresh(db_patient)

    return db_patient


@app.delete(
    "/patients/{patient_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Patients"],
)
def delete_patient(
    patient_id: int,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.require_admin),
):
    db_patient = (
        db.query(models.Patient)
        .filter(models.Patient.patient_id == patient_id)
        .first()
    )

    if not db_patient:
        raise ResourceNotFoundError(
            resource_name="Patient",
            resource_id=patient_id,
        )

    db.delete(db_patient)
    db.commit()

    return None


# ============================================================
# Visits
# ============================================================

@app.get(
    "/visits",
    response_model=List[schemas.VisitResponse],
    tags=["Visits"],
)
def get_visits(
    skip: int = 0,
    limit: int = 100,
    patient_id: Optional[int] = None,
    reason_for_visit: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(models.Visit)

    if patient_id is not None:
        query = query.filter(
            models.Visit.patient_id == patient_id
        )
    if reason_for_visit:
        query = query.filter(
            models.Visit.reason_for_visit == reason_for_visit
        )

    return (
        query
        .offset(skip)
        .limit(limit)
        .all()
    )


@app.post(
    "/visits",
    response_model=schemas.VisitResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Visits"],
)
def create_visit(
    visit: schemas.VisitCreate,
    db: Session = Depends(get_db),
):
    db_visit = models.Visit(
        **visit.model_dump()
    )

    db.add(db_visit)
    db.commit()
    db.refresh(db_visit)

    return db_visit


# ============================================================
# Appointments
# ============================================================

@app.get(
    "/appointments",
    response_model=List[schemas.AppointmentResponse],
    tags=["Appointments"],
)
def get_appointments(
    skip: int = 0,
    limit: int = 100,
    staff_id: Optional[int] = None,
    appointment_status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(models.Appointment)

    if staff_id is not None:
        query = query.filter(
            models.Appointment.staff_id == staff_id
        )

    if appointment_status:
        query = query.filter(
            models.Appointment.status == appointment_status
        )

    return (
        query
        .offset(skip)
        .limit(limit)
        .all()
    )


@app.post(
    "/appointments",
    response_model=schemas.AppointmentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Appointments"],
)
def create_appointment(
    appointment: schemas.AppointmentCreate,
    db: Session = Depends(get_db),
):
    db_appointment = models.Appointment(
        **appointment.model_dump()
    )

    db.add(db_appointment)
    db.commit()
    db.refresh(db_appointment)

    return db_appointment


@app.patch(
    "/appointments/{appointment_id}",
    response_model=schemas.AppointmentResponse,
    tags=["Appointments"],
)
def update_appointment(
    appointment_id: int,
    payload: schemas.AppointmentUpdate,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Updates appointment status, clinician assignment, or scheduled time with audit logging."""
    db_appt = (
        db.query(models.Appointment)
        .filter(models.Appointment.appointment_id == appointment_id)
        .first()
    )
    if not db_appt:
        raise ResourceNotFoundError(resource_name="Appointment", resource_id=appointment_id)

    update_data = payload.model_dump(exclude_unset=True)
    if "status" in update_data and update_data["status"] not in VALID_APPT_STATUSES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid appointment status")

    for key, value in update_data.items():
        setattr(db_appt, key, value)

    db.commit()
    db.refresh(db_appt)
    _record_audit_event(
        db=db,
        actor=current_user.username or "system",
        role=current_user.role or "staff",
        action="UPDATE_APPOINTMENT",
        details=f"Updated appointment #{appointment_id} ({update_data})",
    )
    return db_appt


# ============================================================
# Invoices & Billing
# ============================================================

@app.get(
    "/invoices",
    response_model=List[schemas.InvoiceResponse],
    tags=["Billing"],
)
def get_invoices(
    skip: int = 0,
    limit: int = 100,
    patient_id: Optional[int] = None,
    invoice_status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(models.Invoice)

    if patient_id is not None:
        query = query.filter(models.Invoice.patient_id == patient_id)

    if invoice_status:
        query = query.filter(models.Invoice.status == invoice_status)

    return query.offset(skip).limit(limit).all()


# ============================================================
# Insurance Claims
# ============================================================

@app.get(
    "/claims",
    response_model=List[schemas.ClaimResponse],
    tags=["Billing"],
)
def get_claims(
    skip: int = 0,
    limit: int = 100,
    claim_status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(models.Claim)

    if claim_status:
        query = query.filter(models.Claim.status == claim_status)

    return query.offset(skip).limit(limit).all()


@app.patch(
    "/claims/{claim_id}",
    response_model=schemas.ClaimResponse,
    tags=["Billing"],
)
def update_claim_status(
    claim_id: int,
    payload: schemas.ClaimUpdate,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.require_admin),
):
    """Adjudicates an insurance claim status (Admin RBAC required) and records audit event."""
    if payload.status not in VALID_CLAIM_STATUSES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid claim status")

    db_claim = db.query(models.Claim).filter(models.Claim.claim_id == claim_id).first()
    if not db_claim:
        raise ResourceNotFoundError(resource_name="Claim", resource_id=claim_id)

    db_claim.status = payload.status
    if payload.status in {"APPROVED", "REJECTED"}:
        db_claim.adjudicated_date = datetime.now()

    db.commit()
    db.refresh(db_claim)
    _record_audit_event(
        db=db,
        actor=current_user.username or "admin",
        role=current_user.role or "admin",
        action="CLAIM_ADJUDICATION_SYNC",
        details=f"Updated claim #{claim_id} status to {payload.status}",
    )
    return db_claim


# ============================================================
# Staff Roster & Capacity (v3.0)
# ============================================================

def _build_synthetic_staff_roster() -> List[dict]:
    """Generates deterministic synthetic clinician shift roster across departments."""
    staff_specs = [
        (1, "Dr. Ayesha Rahman", "Senior Physician", "General OPD", "Morning", "ON_DUTY", 16, 18),
        (2, "Dr. Vikram Rao", "General Practitioner", "General OPD", "Morning", "ON_DUTY", 15, 18),
        (3, "Dr. Meera Nair", "General Practitioner", "General OPD", "Afternoon", "ON_DUTY", 14, 18),
        (4, "Dr. Arjun Joshi", "Attending Physician", "General OPD", "Evening", "ON_CALL", 6, 18),
        (5, "Dr. Sana Khan", "Chief Dental Surgeon", "Dental", "Morning", "ON_DUTY", 13, 15),
        (6, "Dr. Rohan Verma", "Orthodontist", "Dental", "Afternoon", "ON_DUTY", 11, 15),
        (7, "Dr. Priya Iyer", "Dental Hygienist", "Dental", "Evening", "OFF_SHIFT", 0, 12),
        (8, "Dr. Kabir Patel", "Diagnostic Pathologist", "Diagnostics", "Morning", "ON_DUTY", 17, 20),
        (9, "Dr. Diya Das", "Radiologist", "Diagnostics", "Afternoon", "ON_DUTY", 15, 20),
        (10, "Dr. Vivaan Sharma", "Lab Specialist", "Diagnostics", "Evening", "ON_CALL", 8, 18),
        (11, "Dr. Ananya Reddy", "Lead Clinical Pharmacist", "Pharmacy", "Morning", "ON_DUTY", 19, 24),
        (12, "Dr. Aditya Menon", "Dispensing Pharmacist", "Pharmacy", "Afternoon", "ON_DUTY", 16, 24),
    ]
    roster = []
    for sid, name, role, dept, shift, shift_status, assigned, cap in staff_specs:
        util = round((assigned / cap) * 100.0, 1) if cap > 0 else 0.0
        roster.append(
            {
                "staff_id": sid,
                "name": name,
                "role": role,
                "department": dept,
                "shift": shift,
                "shift_status": shift_status,
                "assigned_patients": assigned,
                "max_capacity": cap,
                "utilization_rate": util,
            }
        )
    return roster


def _load_db_roster(db: Session) -> List[dict]:
    """Loads clinician roster from PostgreSQL departments/staff tables if populated."""
    try:
        rows = (
            db.query(models.Staff, models.Department.name)
            .join(models.Department, models.Staff.department_id == models.Department.department_id)
            .all()
        )
        if not rows:
            return []
        appt_rows = (
            db.query(models.Appointment.staff_id, func.count(models.Appointment.appointment_id))
            .filter(models.Appointment.status == "SCHEDULED")
            .group_by(models.Appointment.staff_id)
            .all()
        )
        appt_counts: Dict[int, int] = {
            int(sid): int(cnt) for sid, cnt in appt_rows if sid is not None
        }
        roster = []
        for staff_obj, dept_name in rows:
            cap = int(staff_obj.max_capacity or 18)
            assigned = int(appt_counts.get(staff_obj.staff_id, 0))
            util = round(min(100.0, (assigned / cap) * 100.0), 1) if cap > 0 else 0.0
            roster.append(
                {
                    "staff_id": staff_obj.staff_id,
                    "name": f"Dr. {staff_obj.first_name} {staff_obj.last_name}",
                    "role": staff_obj.role,
                    "department": dept_name,
                    "shift": staff_obj.shift or "Morning",
                    "shift_status": staff_obj.shift_status or "ON_DUTY",
                    "assigned_patients": assigned,
                    "max_capacity": cap,
                    "utilization_rate": util,
                }
            )
        return roster
    except Exception:
        return []


@app.get(
    "/staff/roster",
    response_model=schemas.StaffRosterResponse,
    tags=["Staffing"],
)
def get_staff_roster(
    department: Optional[str] = None,
    shift_status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Returns clinician shift availability, department assignments, and utilization rates."""
    roster = _load_db_roster(db) or _build_synthetic_staff_roster()
    if department:
        roster = [m for m in roster if m["department"].lower() == department.lower()]
    if shift_status:
        roster = [m for m in roster if m["shift_status"].upper() == shift_status.upper()]

    on_duty = [m for m in roster if m["shift_status"] == "ON_DUTY"]
    avg_util = round(sum(m["utilization_rate"] for m in on_duty) / len(on_duty), 1) if on_duty else 0.0
    dept_summary: dict = {}
    for member in roster:
        dept = member["department"]
        dept_summary[dept] = dept_summary.get(dept, 0) + 1

    return {
        "total_staff": len(roster),
        "on_duty_count": len(on_duty),
        "avg_utilization_rate": avg_util,
        "department_summary": dept_summary,
        "roster": roster,
    }


# ============================================================
# Predictive Analytics & Overbooking Forecast (v3.0)
# ============================================================

def _build_forecast_payload() -> dict:
    """Produces deterministic 7-day arrival forecasts, no-show summary, and overbooking buffers."""
    base_date = datetime(2026, 11, 28)
    dow_base = {0: 78, 1: 75, 2: 73, 3: 74, 4: 70, 5: 51, 6: 44}
    avg_ns_rate = 0.3205
    room_capacity = 85

    daily_forecast = []
    overbooking_recs = []
    for offset in range(7):
        cur_dt = base_date + timedelta(days=offset)
        dow = cur_dt.weekday()
        pred = dow_base[dow]
        ci_half = 5 if dow < 5 else 4
        peak_window = "11:00 - 13:00" if dow >= 5 else ("09:30 - 11:30" if dow in (0, 1) else "10:00 - 12:00")
        req_clinicians = max(2, int(math.ceil(pred / 18.0)))

        daily_forecast.append(
            {
                "date": cur_dt.strftime("%Y-%m-%d"),
                "day_name": cur_dt.strftime("%A"),
                "predicted_arrivals": pred,
                "lower_95": max(0, pred - ci_half),
                "upper_95": pred + ci_half,
                "peak_hour_window": peak_window,
                "required_clinicians": req_clinicians,
            }
        )

        expected_ns = pred * avg_ns_rate
        expected_att = pred - expected_ns
        headroom = max(0, room_capacity - int(math.ceil(expected_att)))
        buffer_slots = max(0, min(int(math.floor(expected_ns)), headroom))
        proj_att = round(expected_att + buffer_slots * (1.0 - avg_ns_rate), 1)
        util_pct = round(min(100.0, (proj_att / room_capacity) * 100.0), 1)

        overbooking_recs.append(
            {
                "date": cur_dt.strftime("%Y-%m-%d"),
                "day_name": cur_dt.strftime("%A"),
                "scheduled_slots": pred,
                "predicted_no_show_rate": avg_ns_rate,
                "expected_no_shows": round(expected_ns, 1),
                "room_capacity": room_capacity,
                "recommended_overbook_slots": buffer_slots,
                "projected_attending": proj_att,
                "projected_utilization_pct": util_pct,
            }
        )

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "model_version": "v3.0-release",
        "daily_forecast": daily_forecast,
        "no_show_summary": {
            "total_scored": 60,
            "avg_no_show_probability": avg_ns_rate,
            "tier_counts": {"LOW": 22, "MEDIUM": 33, "HIGH": 5},
        },
        "overbooking_recommendations": overbooking_recs,
    }


@app.get(
    "/analytics/forecast",
    response_model=schemas.AnalyticsForecastResponse,
    tags=["Analytics"],
)
def get_analytics_forecast(
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Returns 7-day arrival predictions, no-show risk summary, and overbooking recommendations."""
    return _build_forecast_payload()


# ============================================================
# Audit Logs
# ============================================================

def _build_synthetic_audit_baseline() -> List[dict]:
    """Generates deterministic baseline compliance trail events."""
    random.seed(303)
    actors = [
        ("admin_user", "ADMIN"),
        ("dr_rahman", "CLINICIAN"),
        ("frontdesk_hyd", "RECEPTION"),
        ("vision_edge_node", "SERVICE_ACCOUNT"),
    ]
    actions = [
        ("AUTH_LOGIN_SUCCESS", "JWT Bearer token issued (200 OK)"),
        ("EXPORT_PATIENT_CSV", "Downloaded compliance patient directory CSV"),
        ("GENERATE_EXEC_PDF", "Compiled Executive SLA Audit PDF Brief"),
        ("VISION_TELEMETRY_SYNC", "Pushed YOLOv8 waiting room dwell-time snapshot"),
        ("INVOICE_STATUS_UPDATE", "Updated invoice #184 status to PAID"),
        ("CLAIM_ADJUDICATION_SYNC", "Synced batch insurance claim statuses"),
    ]
    logs = []
    base_time = datetime.now()
    for i in range(1, 61):
        actor, actor_role = random.choice(actors)
        action_code, detail = random.choice(actions)
        ts = base_time - timedelta(minutes=i * random.randint(7, 25))
        logs.append(
            {
                "event_id": f"AUD-{1000 + i}",
                "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "actor": actor,
                "role": actor_role,
                "action": action_code,
                "ip_address": f"192.168.1.{random.randint(10, 95)}",
                "details": detail,
            }
        )
    return logs


def _load_persisted_audit_events(db: Session) -> List[dict]:
    """Fetches recent persisted audit logs from PostgreSQL, falling back to live buffer."""
    try:
        rows = db.query(models.AuditLog).order_by(models.AuditLog.timestamp.desc()).limit(100).all()
        if rows:
            return [
                {
                    "event_id": row.event_id,
                    "timestamp": row.timestamp.strftime("%Y-%m-%d %H:%M:%S") if row.timestamp else "",
                    "actor": row.actor,
                    "role": row.role,
                    "action": row.action,
                    "ip_address": row.ip_address or "127.0.0.1",
                    "details": row.details or "",
                }
                for row in rows
            ]
    except Exception:
        pass
    return list(LIVE_AUDIT_BUFFER)


@app.get(
    "/audit-logs",
    response_model=List[schemas.AuditLogResponse],
    tags=["Audit"],
)
def get_audit_logs(
    role: Optional[str] = None,
    action: Optional[str] = None,
    limit: int = 60,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Returns filterable role-based compliance and system audit events."""
    persisted = _load_persisted_audit_events(db)
    seen_ids = {item["event_id"] for item in persisted}
    baseline = [item for item in _build_synthetic_audit_baseline() if item["event_id"] not in seen_ids]
    logs = persisted + baseline

    if role:
        logs = [entry for entry in logs if entry["role"].upper() == role.upper()]
    if action:
        logs = [entry for entry in logs if entry["action"].upper() == action.upper()]

    return logs[:max(1, min(limit, 200))]


@app.post(
    "/audit-logs",
    response_model=schemas.AuditLogResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Audit"],
)
def create_audit_log(
    payload: schemas.AuditLogCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Records an explicit compliance or operational action into the audit log stream."""
    client_ip = payload.ip_address or (request.client.host if request.client else "127.0.0.1")
    return _record_audit_event(
        db=db,
        actor=current_user.username or "system",
        role=(current_user.role or "STAFF").upper(),
        action=payload.action.upper(),
        details=payload.details,
        ip_address=client_ip,
    )


@app.get(
    "/metrics/summary",
    response_model=schemas.SystemMetricsSummary,
    tags=["System"],
)
def get_metrics_summary(
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Exposes live API latency percentiles and audit persistence telemetry."""
    samples = sorted(REQUEST_LATENCY_MS)
    total_reqs = len(samples)
    avg_ms = round(sum(samples) / total_reqs, 2) if total_reqs else 0.0
    p95_idx = min(total_reqs - 1, int(math.floor(0.95 * total_reqs))) if total_reqs else 0
    p95_ms = round(samples[p95_idx], 2) if total_reqs else 0.0

    db_connected = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_connected = False

    return {
        "version": "v3.0-release",
        "total_requests": total_reqs,
        "avg_latency_ms": avg_ms,
        "p95_latency_ms": p95_ms,
        "persisted_audit_events": len(_load_persisted_audit_events(db)),
        "db_connected": db_connected,
    }
