from datetime import date, datetime
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


# --- AUTH ---
class UserProfileResponse(BaseModel):
    username: str
    role: str


# --- PATIENTS ---
class PatientBase(BaseModel):
    first_name: str = Field(min_length=1, max_length=50)
    last_name: str = Field(min_length=1, max_length=50)
    date_of_birth: date
    contact_number: Optional[str] = Field(default=None, max_length=20)


class PatientCreate(PatientBase):
    pass


class PatientUpdate(BaseModel):
    first_name: Optional[str] = Field(default=None, min_length=1, max_length=50)
    last_name: Optional[str] = Field(default=None, min_length=1, max_length=50)
    date_of_birth: Optional[date] = None
    contact_number: Optional[str] = Field(default=None, max_length=20)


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
    department: str = "General OPD"
    lead_time_days: int = Field(default=7, ge=0, le=365)
    prior_no_show_count: int = Field(default=0, ge=0, le=50)
    sms_reminder_sent: bool = True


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
    department: Optional[str] = None
    sms_reminder_sent: Optional[bool] = None


# --- INVOICES ---
class InvoiceBase(BaseModel):
    patient_id: int
    appointment_id: Optional[int] = None
    amount: float = Field(ge=0.0)
    status: str = "ISSUED"


class InvoiceCreate(InvoiceBase):
    pass


class InvoiceUpdate(BaseModel):
    status: str


class InvoiceResponse(InvoiceBase):
    invoice_id: int
    issued_date: datetime
    paid_date: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# --- CLAIMS ---
class ClaimBase(BaseModel):
    invoice_id: int
    claim_code: str = Field(min_length=1, max_length=50)
    claim_amount: float = Field(ge=0.0)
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


# --- STAFF ROSTER ---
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


class StaffUpdate(BaseModel):
    shift: Optional[str] = None
    shift_status: Optional[str] = None
    max_capacity: Optional[int] = Field(default=None, ge=1, le=100)


class StaffRosterResponse(BaseModel):
    total_staff: int
    on_duty_count: int
    avg_utilization_rate: float
    department_summary: Dict[str, int]
    roster: List[StaffMemberRoster]


# --- ANALYTICS FORECAST ---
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


class AnalyticsSummaryResponse(BaseModel):
    version: str
    total_patients: int
    total_appointments: int
    completed_appointments: int
    no_show_appointments: int
    scheduled_appointments: int
    completion_rate: float
    no_show_rate: float
    total_invoices: int
    paid_revenue: float
    pending_revenue: float
    total_claims: int
    approved_claims: int
    rejected_claims: int
    claim_rejection_rate: float


# --- AUDIT LOGS ---
class AuditLogCreate(BaseModel):
    action: str = Field(min_length=1, max_length=80)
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


# --- OPERATIONAL TOGGLES ---
class OperationalTogglePayload(BaseModel):
    auto_overbook: Optional[bool] = None
    sms_escalation: Optional[bool] = None
    float_dispatch: Optional[bool] = None


class OperationalTogglesResponse(BaseModel):
    auto_overbook: bool
    sms_escalation: bool
    float_dispatch: bool
    updated_by: str
    updated_at: str


# --- SYSTEM METRICS SUMMARY ---
class SystemMetricsSummary(BaseModel):
    version: str
    total_requests: int
    avg_latency_ms: float
    p95_latency_ms: float
    persisted_audit_events: int
    db_connected: bool


# --- DEEP HEALTH CHECK ---
class DeepHealthResponse(BaseModel):
    status: str
    service: str
    version: str
    db_status: str
    db_latency_ms: float
    active_services: Dict[str, str]
    timestamp: str
