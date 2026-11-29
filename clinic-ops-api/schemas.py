from datetime import date, datetime
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict


# --- PATIENTS ---
class PatientBase(BaseModel):
    first_name: str
    last_name: str
    date_of_birth: date
    contact_number: Optional[str] = None


class PatientCreate(PatientBase):
    pass


class PatientUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    date_of_birth: Optional[date] = None
    contact_number: Optional[str] = None


class PatientResponse(PatientBase):
    patient_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# --- VISITS ---
class VisitBase(BaseModel):
    patient_id: int
    visit_date: datetime
    reason_for_visit: Optional[str] = None
    notes: Optional[str] = None


class VisitCreate(VisitBase):
    pass


class VisitResponse(VisitBase):
    visit_id: int

    model_config = ConfigDict(from_attributes=True)


# --- APPOINTMENTS ---
class AppointmentBase(BaseModel):
    patient_id: int
    staff_id: int
    scheduled_time: datetime
    status: str = "SCHEDULED"


class AppointmentCreate(AppointmentBase):
    pass


class AppointmentResponse(AppointmentBase):
    appointment_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AppointmentUpdate(BaseModel):
    status: Optional[str] = None
    staff_id: Optional[int] = None
    scheduled_time: Optional[datetime] = None


# --- INVOICES ---
class InvoiceBase(BaseModel):
    patient_id: int
    appointment_id: Optional[int] = None
    amount: float
    status: str = "ISSUED"


class InvoiceCreate(InvoiceBase):
    pass


class InvoiceResponse(InvoiceBase):
    invoice_id: int
    issued_date: datetime
    paid_date: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# --- CLAIMS ---
class ClaimBase(BaseModel):
    invoice_id: int
    claim_code: str
    claim_amount: float
    status: str = "SUBMITTED"


class ClaimCreate(ClaimBase):
    pass


class ClaimResponse(ClaimBase):
    claim_id: int
    submission_date: datetime
    adjudicated_date: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ClaimUpdate(BaseModel):
    status: str


# --- STAFF ROSTER (v3.0) ---
class StaffMemberRoster(BaseModel):
    staff_id: int
    name: str
    role: str
    department: str
    shift: str
    shift_status: str
    assigned_patients: int
    max_capacity: int
    utilization_rate: float


class StaffRosterResponse(BaseModel):
    total_staff: int
    on_duty_count: int
    avg_utilization_rate: float
    department_summary: Dict[str, int]
    roster: List[StaffMemberRoster]


# --- ANALYTICS FORECAST (v3.0) ---
class DailyForecastItem(BaseModel):
    date: str
    day_name: str
    predicted_arrivals: int
    lower_95: int
    upper_95: int
    peak_hour_window: str
    required_clinicians: int


class OverbookingRecommendationItem(BaseModel):
    date: str
    day_name: str
    scheduled_slots: int
    predicted_no_show_rate: float
    expected_no_shows: float
    room_capacity: int
    recommended_overbook_slots: int
    projected_attending: float
    projected_utilization_pct: float


class NoShowSummary(BaseModel):
    total_scored: int
    avg_no_show_probability: float
    tier_counts: Dict[str, int]


class AnalyticsForecastResponse(BaseModel):
    generated_at: str
    model_version: str
    daily_forecast: List[DailyForecastItem]
    no_show_summary: NoShowSummary
    overbooking_recommendations: List[OverbookingRecommendationItem]


# --- AUDIT LOGS (v3.0) ---
class AuditLogCreate(BaseModel):
    action: str
    details: str
    ip_address: Optional[str] = "127.0.0.1"


class AuditLogResponse(BaseModel):
    event_id: str
    timestamp: str
    actor: str
    role: str
    action: str
    ip_address: str
    details: str


# --- SYSTEM METRICS SUMMARY (v3.1) ---
class SystemMetricsSummary(BaseModel):
    version: str
    total_requests: int
    avg_latency_ms: float
    p95_latency_ms: float
    persisted_audit_events: int
    db_connected: bool


# --- DEEP HEALTH CHECK (v3.0) ---
class DeepHealthResponse(BaseModel):
    status: str
    service: str
    version: str
    db_status: str
    db_latency_ms: float
    active_services: Dict[str, str]
    timestamp: str
