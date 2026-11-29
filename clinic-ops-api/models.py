from datetime import date, datetime
from typing import Optional

from sqlalchemy import Date, ForeignKey, Integer, Numeric, String, Text, TIMESTAMP, func
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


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
    patient_id: Mapped[Optional[int]] = mapped_column(Integer, index=True, nullable=True)
    visit_date: Mapped[datetime] = mapped_column(TIMESTAMP, nullable=False)
    reason_for_visit: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class Appointment(Base):
    __tablename__ = "appointments"

    appointment_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    patient_id: Mapped[Optional[int]] = mapped_column(Integer, index=True, nullable=True)
    staff_id: Mapped[Optional[int]] = mapped_column(Integer, index=True, nullable=True)
    scheduled_time: Mapped[datetime] = mapped_column(TIMESTAMP, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="SCHEDULED")
    created_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now())


class Invoice(Base):
    __tablename__ = "invoices"

    invoice_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    patient_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    appointment_id: Mapped[Optional[int]] = mapped_column(Integer, index=True, nullable=True)
    amount: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="ISSUED")
    issued_date: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now())
    paid_date: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, nullable=True)


class Claim(Base):
    __tablename__ = "claims"

    claim_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    invoice_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    claim_code: Mapped[str] = mapped_column(String(50), nullable=False)
    claim_amount: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="SUBMITTED")
    submission_date: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now())
    adjudicated_date: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, nullable=True)


class Department(Base):
    __tablename__ = "departments"

    department_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now())


class Staff(Base):
    __tablename__ = "staff"

    staff_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    department_id: Mapped[int] = mapped_column(Integer, ForeignKey("departments.department_id"), nullable=False, index=True)
    first_name: Mapped[str] = mapped_column(String(50), nullable=False)
    last_name: Mapped[str] = mapped_column(String(50), nullable=False)
    role: Mapped[str] = mapped_column(String(50), nullable=False)
    email: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    shift: Mapped[str] = mapped_column(String(20), nullable=False, default="Morning")
    shift_status: Mapped[str] = mapped_column(String(20), nullable=False, default="ON_DUTY")
    max_capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=18)
    created_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP, server_default=func.now())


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
