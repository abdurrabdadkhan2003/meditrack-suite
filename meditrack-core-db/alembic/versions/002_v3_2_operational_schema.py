"""Add shift metadata, audit logs, appointment ML columns, and operational toggles.

Revision ID: 002_v3_2_operational
Revises: 001_baseline
Create Date: 2026-12-08
"""
from alembic import op
import sqlalchemy as sa

revision = "002_v3_2_operational"
down_revision = "001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("staff", sa.Column("shift", sa.String(20), server_default="Morning", nullable=False))
    op.add_column("staff", sa.Column("shift_status", sa.String(20), server_default="ON_DUTY", nullable=False))
    op.add_column("staff", sa.Column("max_capacity", sa.Integer, server_default="18", nullable=False))

    op.add_column(
        "appointments",
        sa.Column("department", sa.String(100), server_default="General OPD", nullable=False),
    )
    op.add_column(
        "appointments",
        sa.Column("lead_time_days", sa.Integer, server_default="7", nullable=False),
    )
    op.add_column(
        "appointments",
        sa.Column("prior_no_show_count", sa.Integer, server_default="0", nullable=False),
    )
    op.add_column(
        "appointments",
        sa.Column("sms_reminder_sent", sa.Boolean, server_default=sa.true(), nullable=False),
    )

    op.create_table(
        "audit_logs",
        sa.Column("audit_id", sa.Integer, primary_key=True),
        sa.Column("event_id", sa.String(32), nullable=False, unique=True),
        sa.Column("timestamp", sa.TIMESTAMP, server_default=sa.func.now(), nullable=False),
        sa.Column("actor", sa.String(80), nullable=False),
        sa.Column("role", sa.String(40), nullable=False),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("ip_address", sa.String(64), server_default="127.0.0.1"),
        sa.Column("details", sa.Text),
    )
    op.create_table(
        "operational_toggles",
        sa.Column("toggle_key", sa.String(64), primary_key=True),
        sa.Column("enabled", sa.Boolean, server_default=sa.true(), nullable=False),
        sa.Column("updated_by", sa.String(80), server_default="system", nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP, server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("operational_toggles")
    op.drop_table("audit_logs")
    op.drop_column("appointments", "sms_reminder_sent")
    op.drop_column("appointments", "prior_no_show_count")
    op.drop_column("appointments", "lead_time_days")
    op.drop_column("appointments", "department")
    op.drop_column("staff", "max_capacity")
    op.drop_column("staff", "shift_status")
    op.drop_column("staff", "shift")
