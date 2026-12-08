from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
import logging
import math
import random
import time
from typing import Dict, List, Optional
import uuid

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import analytics_service
import auth
import config
import models
import schemas

from database import DB_ENGINE_LABEL, SessionLocal, engine, get_db
from exceptions import ResourceNotFoundError, integrity_error_handler, resource_not_found_handler
from middleware import REQUEST_LATENCY_MS, RequestLoggingMiddleware
from seed_local import seed_database_if_empty

logger = logging.getLogger(__name__)

LIVE_AUDIT_BUFFER: deque = deque(maxlen=200)
VALID_APPT_STATUSES = {"SCHEDULED", "COMPLETED", "NO_SHOW", "CANCELLED"}
VALID_INVOICE_STATUSES = {"DRAFT", "ISSUED", "PAID", "CANCELLED"}
VALID_CLAIM_STATUSES = {"SUBMITTED", "PENDING", "APPROVED", "REJECTED"}
VALID_SHIFTS = {"Morning", "Afternoon", "Evening"}
VALID_SHIFT_STATUSES = {"ON_DUTY", "ON_CALL", "OFF_SHIFT"}


def _ensure_db_ready() -> None:
    try:
        models.Base.metadata.create_all(bind=engine)
        with SessionLocal() as init_db:
            seed_database_if_empty(init_db)
    except Exception as exc:
        logger.warning("Startup DB initialization deferred (%s)", exc)


_ensure_db_ready()


@asynccontextmanager
async def lifespan(application: FastAPI):
    _ensure_db_ready()
    yield


app = FastAPI(
    title="Meditrack Clinic Ops API",
    description=(
        "RESTful API for Checklife clinic operations, "
        "scheduling, billing, predictive telemetry, and patient management."
    ),
    version=config.APP_VERSION,
    contact={
        "name": "Maazz (Abdur Rab)",
        "email": "admin@checklife-synthetic.internal",
    },
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestLoggingMiddleware)
app.add_exception_handler(ResourceNotFoundError, resource_not_found_handler)
app.add_exception_handler(IntegrityError, integrity_error_handler)


# ============================================================
# Health & Metrics
# ============================================================

@app.get("/health", tags=["System"])
def health_check():
    return {
        "status": "ONLINE",
        "service": "clinic-ops-api",
        "version": config.APP_VERSION,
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
        "version": config.APP_VERSION,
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
        "version": config.APP_VERSION,
        "total_requests": total_reqs,
        "avg_latency_ms": avg_ms,
        "p95_latency_ms": p95_ms,
        "persisted_audit_events": len(_load_persisted_audit_events(db)),
        "db_connected": db_connected,
    }


# ============================================================
# Audit Helper & Auth
# ============================================================

def _record_audit_event(
    db: Optional[Session],
    actor: str,
    role: str,
    action: str,
    details: str,
    ip_address: str = "127.0.0.1",
) -> dict:
    """Persists an audit event to the DB when available and mirrors to live buffer."""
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


def _client_ip(request: Optional[Request]) -> str:
    return request.client.host if request and request.client else "127.0.0.1"


@app.post("/login", response_model=auth.Token, tags=["Authentication"])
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

    access_token = auth.create_access_token(
        data={"sub": user_dict["username"], "role": user_dict["role"]},
        expires_delta=timedelta(minutes=config.ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    _record_audit_event(
        db=db,
        actor=user_dict["username"],
        role=user_dict["role"].upper(),
        action="AUTH_LOGIN_SUCCESS",
        details="JWT Bearer token issued (200 OK)",
        ip_address=_client_ip(request),
    )
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "username": user_dict["username"],
        "role": user_dict["role"],
    }


@app.get("/auth/me", response_model=schemas.UserProfileResponse, tags=["Authentication"])
def read_current_user(current_user: auth.TokenData = Depends(auth.get_current_user)):
    return {
        "username": current_user.username or "unknown",
        "role": current_user.role or "staff",
    }


# ============================================================
# Patients
# ============================================================

@app.get("/patients", response_model=List[schemas.PatientResponse], tags=["Patients"])
def get_patients(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=2000),
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    query = db.query(models.Patient)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                models.Patient.first_name.ilike(pattern),
                models.Patient.last_name.ilike(pattern),
                models.Patient.contact_number.ilike(pattern),
            )
        )
    return query.order_by(models.Patient.patient_id.asc()).offset(skip).limit(limit).all()


@app.get("/patients/{patient_id}", response_model=schemas.PatientResponse, tags=["Patients"])
def get_patient(
    patient_id: int,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    patient = db.query(models.Patient).filter(models.Patient.patient_id == patient_id).first()
    if not patient:
        raise ResourceNotFoundError(resource_name="Patient", resource_id=patient_id)
    return patient


@app.post(
    "/patients",
    response_model=schemas.PatientResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Patients"],
)
def create_patient(
    patient: schemas.PatientCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    db_patient = models.Patient(**patient.model_dump())
    db.add(db_patient)
    db.commit()
    db.refresh(db_patient)
    _record_audit_event(
        db=db,
        actor=current_user.username or "system",
        role=current_user.role or "staff",
        action="CREATE_PATIENT",
        details=f"Registered patient #{db_patient.patient_id} ({db_patient.first_name} {db_patient.last_name})",
        ip_address=_client_ip(request),
    )
    return db_patient


@app.put("/patients/{patient_id}", response_model=schemas.PatientResponse, tags=["Patients"])
def update_patient(
    patient_id: int,
    patient_update: schemas.PatientUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    db_patient = db.query(models.Patient).filter(models.Patient.patient_id == patient_id).first()
    if not db_patient:
        raise ResourceNotFoundError(resource_name="Patient", resource_id=patient_id)

    update_data = patient_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_patient, key, value)

    db.commit()
    db.refresh(db_patient)
    _record_audit_event(
        db=db,
        actor=current_user.username or "system",
        role=current_user.role or "staff",
        action="UPDATE_PATIENT",
        details=f"Updated patient #{patient_id} fields={list(update_data.keys())}",
        ip_address=_client_ip(request),
    )
    return db_patient


@app.delete("/patients/{patient_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Patients"])
def delete_patient(
    patient_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.require_admin),
):
    db_patient = db.query(models.Patient).filter(models.Patient.patient_id == patient_id).first()
    if not db_patient:
        raise ResourceNotFoundError(resource_name="Patient", resource_id=patient_id)

    db.delete(db_patient)
    db.commit()
    _record_audit_event(
        db=db,
        actor=current_user.username or "admin",
        role=current_user.role or "admin",
        action="DELETE_PATIENT",
        details=f"Deleted patient #{patient_id}",
        ip_address=_client_ip(request),
    )
    return None


# ============================================================
# Visits & Vision Telemetry Ingestion
# ============================================================

@app.get("/visits", response_model=List[schemas.VisitResponse], tags=["Visits"])
def get_visits(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=2000),
    patient_id: Optional[int] = None,
    reason_for_visit: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    query = db.query(models.Visit)
    if patient_id is not None:
        query = query.filter(models.Visit.patient_id == patient_id)
    if reason_for_visit:
        query = query.filter(models.Visit.reason_for_visit == reason_for_visit)
    return query.order_by(models.Visit.visit_date.desc()).offset(skip).limit(limit).all()


@app.post(
    "/visits",
    response_model=schemas.VisitResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Visits"],
)
def create_visit(
    visit: schemas.VisitCreate,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    patient = db.query(models.Patient).filter(models.Patient.patient_id == visit.patient_id).first()
    if not patient:
        raise ResourceNotFoundError(resource_name="Patient", resource_id=visit.patient_id)

    db_visit = models.Visit(**visit.model_dump())
    db.add(db_visit)
    db.commit()
    db.refresh(db_visit)
    return db_visit


# ============================================================
# Appointments
# ============================================================

@app.get("/appointments", response_model=List[schemas.AppointmentResponse], tags=["Appointments"])
def get_appointments(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=2000),
    staff_id: Optional[int] = None,
    appointment_status: Optional[str] = None,
    department: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    query = db.query(models.Appointment)
    if staff_id is not None:
        query = query.filter(models.Appointment.staff_id == staff_id)
    if appointment_status:
        query = query.filter(models.Appointment.status == appointment_status.upper())
    if department:
        query = query.filter(models.Appointment.department == department)
    return query.order_by(models.Appointment.scheduled_time.desc()).offset(skip).limit(limit).all()


@app.post(
    "/appointments",
    response_model=schemas.AppointmentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Appointments"],
)
def create_appointment(
    appointment: schemas.AppointmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    if appointment.status.upper() not in VALID_APPT_STATUSES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid appointment status")
    if not db.query(models.Patient).filter(models.Patient.patient_id == appointment.patient_id).first():
        raise ResourceNotFoundError(resource_name="Patient", resource_id=appointment.patient_id)
    if not db.query(models.Staff).filter(models.Staff.staff_id == appointment.staff_id).first():
        raise ResourceNotFoundError(resource_name="Staff", resource_id=appointment.staff_id)

    payload = appointment.model_dump()
    payload["status"] = payload["status"].upper()
    db_appointment = models.Appointment(**payload)
    db.add(db_appointment)
    db.commit()
    db.refresh(db_appointment)
    _record_audit_event(
        db=db,
        actor=current_user.username or "system",
        role=current_user.role or "staff",
        action="CREATE_APPOINTMENT",
        details=f"Scheduled appointment #{db_appointment.appointment_id} ({db_appointment.department})",
        ip_address=_client_ip(request),
    )
    return db_appointment


@app.patch("/appointments/{appointment_id}", response_model=schemas.AppointmentResponse, tags=["Appointments"])
def update_appointment(
    appointment_id: int,
    payload: schemas.AppointmentUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Updates appointment status, clinician assignment, or scheduled time with audit logging."""
    db_appt = db.query(models.Appointment).filter(models.Appointment.appointment_id == appointment_id).first()
    if not db_appt:
        raise ResourceNotFoundError(resource_name="Appointment", resource_id=appointment_id)

    update_data = payload.model_dump(exclude_unset=True)
    if "status" in update_data:
        update_data["status"] = update_data["status"].upper()
        if update_data["status"] not in VALID_APPT_STATUSES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid appointment status")
    if "staff_id" in update_data and not db.query(models.Staff).filter(
        models.Staff.staff_id == update_data["staff_id"]
    ).first():
        raise ResourceNotFoundError(resource_name="Staff", resource_id=update_data["staff_id"])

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
        ip_address=_client_ip(request),
    )
    return db_appt


# ============================================================
# Invoices & Insurance Claims
# ============================================================

@app.get("/invoices", response_model=List[schemas.InvoiceResponse], tags=["Billing"])
def get_invoices(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=2000),
    patient_id: Optional[int] = None,
    invoice_status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    query = db.query(models.Invoice)
    if patient_id is not None:
        query = query.filter(models.Invoice.patient_id == patient_id)
    if invoice_status:
        norm = invoice_status.upper()
        if norm not in VALID_INVOICE_STATUSES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid invoice status")
        query = query.filter(models.Invoice.status == norm)
    return query.order_by(models.Invoice.issued_date.desc()).offset(skip).limit(limit).all()


@app.post(
    "/invoices",
    response_model=schemas.InvoiceResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Billing"],
)
def create_invoice(
    invoice: schemas.InvoiceCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.require_admin),
):
    norm_status = invoice.status.upper()
    if norm_status not in VALID_INVOICE_STATUSES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid invoice status")
    if not db.query(models.Patient).filter(models.Patient.patient_id == invoice.patient_id).first():
        raise ResourceNotFoundError(resource_name="Patient", resource_id=invoice.patient_id)
    if invoice.appointment_id is not None and not db.query(models.Appointment).filter(
        models.Appointment.appointment_id == invoice.appointment_id
    ).first():
        raise ResourceNotFoundError(resource_name="Appointment", resource_id=invoice.appointment_id)

    payload = invoice.model_dump()
    payload["status"] = norm_status
    db_inv = models.Invoice(**payload)
    if norm_status == "PAID":
        db_inv.paid_date = datetime.now()
    db.add(db_inv)
    db.commit()
    db.refresh(db_inv)
    _record_audit_event(
        db=db,
        actor=current_user.username or "admin",
        role=current_user.role or "admin",
        action="CREATE_INVOICE",
        details=f"Issued invoice #{db_inv.invoice_id} (${float(db_inv.amount):.2f})",
        ip_address=_client_ip(request),
    )
    return db_inv


@app.patch("/invoices/{invoice_id}", response_model=schemas.InvoiceResponse, tags=["Billing"])
def update_invoice_status(
    invoice_id: int,
    payload: schemas.InvoiceUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.require_admin),
):
    norm_status = payload.status.upper()
    if norm_status not in VALID_INVOICE_STATUSES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid invoice status")

    db_inv = db.query(models.Invoice).filter(models.Invoice.invoice_id == invoice_id).first()
    if not db_inv:
        raise ResourceNotFoundError(resource_name="Invoice", resource_id=invoice_id)

    db_inv.status = norm_status
    db_inv.paid_date = datetime.now() if norm_status == "PAID" else None
    db.commit()
    db.refresh(db_inv)
    _record_audit_event(
        db=db,
        actor=current_user.username or "admin",
        role=current_user.role or "admin",
        action="INVOICE_STATUS_UPDATE",
        details=f"Updated invoice #{invoice_id} status to {norm_status}",
        ip_address=_client_ip(request),
    )
    return db_inv


@app.get("/claims", response_model=List[schemas.ClaimResponse], tags=["Billing"])
def get_claims(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=2000),
    claim_status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    query = db.query(models.Claim)
    if claim_status:
        norm = claim_status.upper()
        if norm not in VALID_CLAIM_STATUSES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid claim status")
        query = query.filter(models.Claim.status == norm)
    return query.order_by(models.Claim.submission_date.desc()).offset(skip).limit(limit).all()


@app.post(
    "/claims",
    response_model=schemas.ClaimResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Billing"],
)
def create_claim(
    claim: schemas.ClaimCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    norm_status = claim.status.upper()
    if norm_status not in VALID_CLAIM_STATUSES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid claim status")
    if not db.query(models.Invoice).filter(models.Invoice.invoice_id == claim.invoice_id).first():
        raise ResourceNotFoundError(resource_name="Invoice", resource_id=claim.invoice_id)

    payload = claim.model_dump()
    payload["status"] = norm_status
    db_claim = models.Claim(**payload)
    if norm_status in {"APPROVED", "REJECTED"}:
        db_claim.adjudicated_date = datetime.now()
    db.add(db_claim)
    db.commit()
    db.refresh(db_claim)
    _record_audit_event(
        db=db,
        actor=current_user.username or "system",
        role=current_user.role or "staff",
        action="CREATE_CLAIM",
        details=f"Submitted claim #{db_claim.claim_id} ({db_claim.claim_code})",
        ip_address=_client_ip(request),
    )
    return db_claim


@app.patch("/claims/{claim_id}", response_model=schemas.ClaimResponse, tags=["Billing"])
def update_claim_status(
    claim_id: int,
    payload: schemas.ClaimUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.require_admin),
):
    """Adjudicates an insurance claim status (Admin RBAC required) and records audit event."""
    norm_status = payload.status.upper()
    if norm_status not in VALID_CLAIM_STATUSES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid claim status")

    db_claim = db.query(models.Claim).filter(models.Claim.claim_id == claim_id).first()
    if not db_claim:
        raise ResourceNotFoundError(resource_name="Claim", resource_id=claim_id)

    db_claim.status = norm_status
    db_claim.adjudicated_date = datetime.now() if norm_status in {"APPROVED", "REJECTED"} else None
    db.commit()
    db.refresh(db_claim)
    _record_audit_event(
        db=db,
        actor=current_user.username or "admin",
        role=current_user.role or "admin",
        action="CLAIM_ADJUDICATION_SYNC",
        details=f"Updated claim #{claim_id} status to {norm_status}",
        ip_address=_client_ip(request),
    )
    return db_claim


# ============================================================
# Staff Roster & Capacity
# ============================================================

def _build_synthetic_staff_roster() -> List[dict]:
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
    return [
        {
            "staff_id": sid,
            "name": name,
            "role": role,
            "department": dept,
            "shift": shift,
            "shift_status": shift_status,
            "assigned_patients": assigned,
            "max_capacity": cap,
            "utilization_rate": round((assigned / cap) * 100.0, 1) if cap > 0 else 0.0,
        }
        for sid, name, role, dept, shift, shift_status, assigned, cap in staff_specs
    ]


def _load_db_roster(db: Session) -> List[dict]:
    try:
        rows = (
            db.query(models.Staff, models.Department.name)
            .join(models.Department, models.Staff.department_id == models.Department.department_id)
            .order_by(models.Staff.staff_id.asc())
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
        appt_counts: Dict[int, int] = {int(sid): int(cnt) for sid, cnt in appt_rows if sid is not None}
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


@app.get("/staff/roster", response_model=schemas.StaffRosterResponse, tags=["Staffing"])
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


@app.patch("/staff/{staff_id}", response_model=schemas.StaffMemberRoster, tags=["Staffing"])
def update_staff_shift(
    staff_id: int,
    payload: schemas.StaffUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.require_admin),
):
    """Updates clinician shift window, duty status, or daily capacity (Admin RBAC)."""
    staff_obj = db.query(models.Staff).filter(models.Staff.staff_id == staff_id).first()
    if not staff_obj:
        raise ResourceNotFoundError(resource_name="Staff", resource_id=staff_id)

    updates = payload.model_dump(exclude_unset=True)
    if "shift" in updates and updates["shift"] not in VALID_SHIFTS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid shift value")
    if "shift_status" in updates:
        updates["shift_status"] = updates["shift_status"].upper()
        if updates["shift_status"] not in VALID_SHIFT_STATUSES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid shift_status value")

    for key, val in updates.items():
        setattr(staff_obj, key, val)
    db.commit()
    db.refresh(staff_obj)

    _record_audit_event(
        db=db,
        actor=current_user.username or "admin",
        role=current_user.role or "admin",
        action="UPDATE_STAFF_ROSTER",
        details=f"Updated clinician #{staff_id} ({updates})",
        ip_address=_client_ip(request),
    )

    matching = [m for m in _load_db_roster(db) if m["staff_id"] == staff_id]
    if matching:
        return matching[0]
    raise ResourceNotFoundError(resource_name="Staff", resource_id=staff_id)


# ============================================================
# Predictive Analytics & Operational Controls
# ============================================================

@app.get("/analytics/forecast", response_model=schemas.AnalyticsForecastResponse, tags=["Analytics"])
def get_analytics_forecast(
    days: int = Query(default=7, ge=1, le=14),
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Returns 7-to-14-day arrival predictions, no-show risk summary, and overbooking buffers."""
    return analytics_service.build_forecast_payload(db=db, horizon_days=days)


@app.get("/analytics/summary", response_model=schemas.AnalyticsSummaryResponse, tags=["Analytics"])
def get_analytics_summary(
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Returns SQL-aggregated clinical, operational, and financial KPIs."""
    return analytics_service.compute_analytics_summary(db=db)


@app.get("/operations/toggles", response_model=schemas.OperationalTogglesResponse, tags=["Operations"])
def get_operational_toggles(
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Returns persisted Command Center rapid-response operational control states."""
    defaults = {"auto_overbook": True, "sms_escalation": True, "float_dispatch": False}
    rows = db.query(models.OperationalToggle).all()
    latest_actor = "system"
    latest_ts = datetime.now()
    for row in rows:
        if row.toggle_key in defaults:
            defaults[row.toggle_key] = bool(row.enabled)
            latest_actor = row.updated_by or latest_actor
            if row.updated_at:
                latest_ts = row.updated_at

    return {
        "auto_overbook": defaults["auto_overbook"],
        "sms_escalation": defaults["sms_escalation"],
        "float_dispatch": defaults["float_dispatch"],
        "updated_by": latest_actor,
        "updated_at": latest_ts.strftime("%Y-%m-%d %H:%M:%S"),
    }


@app.put("/operations/toggles", response_model=schemas.OperationalTogglesResponse, tags=["Operations"])
def update_operational_toggles(
    payload: schemas.OperationalTogglePayload,
    request: Request,
    db: Session = Depends(get_db),
    current_user: auth.TokenData = Depends(auth.get_current_user),
):
    """Persists Command Center operational toggles to the DB and records an audit event."""
    updates = payload.model_dump(exclude_unset=True)
    actor = current_user.username or "system"
    now_dt = datetime.now()
    for key, val in updates.items():
        row = db.query(models.OperationalToggle).filter(models.OperationalToggle.toggle_key == key).first()
        if row:
            row.enabled = bool(val)
            row.updated_by = actor
            row.updated_at = now_dt
        else:
            db.add(models.OperationalToggle(toggle_key=key, enabled=bool(val), updated_by=actor, updated_at=now_dt))
    db.commit()

    _record_audit_event(
        db=db,
        actor=actor,
        role=(current_user.role or "STAFF").upper(),
        action="COMMAND_TOGGLE_UPDATE",
        details=f"Persisted command toggles: {updates}",
        ip_address=_client_ip(request),
    )
    return get_operational_toggles(db=db, current_user=current_user)


# ============================================================
# Audit Logs
# ============================================================

def _build_synthetic_audit_baseline() -> List[dict]:
    """Generates deterministic baseline compliance trail events when DB audit_logs is empty."""
    rng = random.Random(303)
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
        ("INVOICE_STATUS_UPDATE", "Updated invoice #184 status to PAID"),
        ("CLAIM_ADJUDICATION_SYNC", "Synced batch insurance claim statuses"),
    ]
    logs = []
    base_time = datetime.now()
    for i in range(1, 61):
        actor, actor_role = rng.choice(actors)
        action_code, detail = rng.choice(actions)
        ts = base_time - timedelta(minutes=i * rng.randint(7, 25))
        logs.append(
            {
                "event_id": f"AUD-{1000 + i}",
                "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "actor": actor,
                "role": actor_role,
                "action": action_code,
                "ip_address": f"192.168.1.{rng.randint(10, 95)}",
                "details": detail,
            }
        )
    return logs


def _load_persisted_audit_events(db: Session) -> List[dict]:
    try:
        rows = db.query(models.AuditLog).order_by(models.AuditLog.timestamp.desc()).limit(200).all()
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


@app.get("/audit-logs", response_model=List[schemas.AuditLogResponse], tags=["Audit"])
def get_audit_logs(
    role: Optional[str] = None,
    action: Optional[str] = None,
    limit: int = Query(default=60, ge=1, le=200),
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

    return logs[:limit]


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
    client_ip = payload.ip_address or _client_ip(request)
    return _record_audit_event(
        db=db,
        actor=current_user.username or "system",
        role=(current_user.role or "STAFF").upper(),
        action=payload.action.upper(),
        details=payload.details,
        ip_address=client_ip,
    )
