from datetime import date, datetime
from typing import Optional

from sqlalchemy import Boolean, Date, Enum, ForeignKey, Integer, Numeric, String, Text, TIMESTAMP, func
from sqlalchemy.orm import Mapped, mapped_column

from database import Base

INVOICE_STATUS_ENUM = Enum(
    "DRAFT",
    "ISSUED",
    "PAID",
    "CANCELLED",
    name="invoice_status",
    create_type=True,
)

CLAIM_STATUS_ENUM = Enum(
    "SUBMITTED",
    "PENDING",
    "APPROVED",
    "REJECTED",
    name="claim_status",
    create_type=True,
)


class Patient(Base):
    __tablename__ = "patients"

    patient_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    first_name: Mapped[str] = mapped_column(String(50), nullable=False)
    last_name: Mapped[str] = mapped_column(String(50), nullable=False)
    date_of_birth: Mapped[date] = mapped_column(Date, nullable=False)
    contact_number: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now())


class Visit(Base):
    __tablename__ = "visits"

    visit_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    patient_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("patients.patient_id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    visit_date: Mapped[datetime] = mapped_column(TIMESTAMP, nullable=False)
    reason_for_visit: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class Department(Base):
    __tablename__ = "departments"

    department_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now())


class Staff(Base):
    __tablename__ = "staff"

    staff_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    department_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("departments.department_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    first_name: Mapped[str] = mapped_column(String(50), nullable=False)
    last_name: Mapped[str] = mapped_column(String(50), nullable=False)
    role: Mapped[str] = mapped_column(String(50), nullable=False)
    email: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    shift: Mapped[str] = mapped_column(String(20), nullable=False, default="Morning")
    shift_status: Mapped[str] = mapped_column(String(20), nullable=False, default="ON_DUTY")
    max_capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=18)
    created_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now())


class Appointment(Base):
    __tablename__ = "appointments"

    appointment_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    patient_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("patients.patient_id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    staff_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("staff.staff_id", ondelete="RESTRICT"),
        index=True,
        nullable=True,
    )
    scheduled_time: Mapped[datetime] = mapped_column(TIMESTAMP, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="SCHEDULED")
    department: Mapped[str] = mapped_column(String(100), default="General OPD", nullable=False)
    lead_time_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    prior_no_show_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sms_reminder_sent: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now())


class Invoice(Base):
    __tablename__ = "invoices"

    invoice_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    patient_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("patients.patient_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    appointment_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("appointments.appointment_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    amount: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(INVOICE_STATUS_ENUM, default="ISSUED", nullable=False)
    issued_date: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now())
    paid_date: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, nullable=True)


class Claim(Base):
    __tablename__ = "claims"

    claim_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    invoice_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("invoices.invoice_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    claim_code: Mapped[str] = mapped_column(String(50), nullable=False)
    claim_amount: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(CLAIM_STATUS_ENUM, default="SUBMITTED", nullable=False)
    submission_date: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now())
    adjudicated_date: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    audit_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    event_id: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    timestamp: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now(), index=True)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), default="127.0.0.1")
    details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class OperationalToggle(Base):
    __tablename__ = "operational_toggles"

    toggle_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[str] = mapped_column(String(80), nullable=False, default="system")
    updated_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now(), onupdate=func.now())
