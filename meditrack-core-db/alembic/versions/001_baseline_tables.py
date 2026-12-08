"""baseline migration for core tables

Revision ID: 001_baseline
Create Date: 2026-09-04
"""
from alembic import op
import sqlalchemy as sa

revision = "001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "patients",
        sa.Column("patient_id", sa.Integer, primary_key=True),
        sa.Column("first_name", sa.String(50), nullable=False),
        sa.Column("last_name", sa.String(50), nullable=False),
        sa.Column("date_of_birth", sa.Date, nullable=False),
        sa.Column("contact_number", sa.String(20)),
        sa.Column("created_at", sa.TIMESTAMP, server_default=sa.func.now()),
    )
    op.create_table(
        "visits",
        sa.Column("visit_id", sa.Integer, primary_key=True),
        sa.Column(
            "patient_id",
            sa.Integer,
            sa.ForeignKey("patients.patient_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("visit_date", sa.TIMESTAMP, nullable=False),
        sa.Column("reason_for_visit", sa.String(255)),
        sa.Column("notes", sa.Text),
    )
    op.create_table(
        "departments",
        sa.Column("department_id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("description", sa.Text),
        sa.Column("created_at", sa.TIMESTAMP, server_default=sa.func.now()),
    )
    op.create_table(
        "staff",
        sa.Column("staff_id", sa.Integer, primary_key=True),
        sa.Column(
            "department_id",
            sa.Integer,
            sa.ForeignKey("departments.department_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("first_name", sa.String(50), nullable=False),
        sa.Column("last_name", sa.String(50), nullable=False),
        sa.Column("role", sa.String(50), nullable=False),
        sa.Column("email", sa.String(100), unique=True, nullable=False),
        sa.Column("created_at", sa.TIMESTAMP, server_default=sa.func.now()),
    )
    op.create_table(
        "appointments",
        sa.Column("appointment_id", sa.Integer, primary_key=True),
        sa.Column(
            "patient_id",
            sa.Integer,
            sa.ForeignKey("patients.patient_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "staff_id",
            sa.Integer,
            sa.ForeignKey("staff.staff_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("scheduled_time", sa.TIMESTAMP, nullable=False),
        sa.Column("status", sa.String(20), server_default="SCHEDULED", nullable=False),
        sa.Column("created_at", sa.TIMESTAMP, server_default=sa.func.now()),
    )
    op.create_table(
        "invoices",
        sa.Column("invoice_id", sa.Integer, primary_key=True),
        sa.Column(
            "patient_id",
            sa.Integer,
            sa.ForeignKey("patients.patient_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "appointment_id",
            sa.Integer,
            sa.ForeignKey("appointments.appointment_id", ondelete="SET NULL"),
        ),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("status", sa.String(20), server_default="ISSUED", nullable=False),
        sa.Column("issued_date", sa.TIMESTAMP, server_default=sa.func.now()),
        sa.Column("paid_date", sa.TIMESTAMP),
    )
    op.create_table(
        "claims",
        sa.Column("claim_id", sa.Integer, primary_key=True),
        sa.Column(
            "invoice_id",
            sa.Integer,
            sa.ForeignKey("invoices.invoice_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("claim_code", sa.String(50), nullable=False),
        sa.Column("claim_amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("status", sa.String(20), server_default="SUBMITTED", nullable=False),
        sa.Column("submission_date", sa.TIMESTAMP, server_default=sa.func.now()),
        sa.Column("adjudicated_date", sa.TIMESTAMP),
    )


def downgrade():
    op.drop_table("claims")
    op.drop_table("invoices")
    op.drop_table("appointments")
    op.drop_table("staff")
    op.drop_table("departments")
    op.drop_table("visits")
    op.drop_table("patients")
