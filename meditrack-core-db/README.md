# Meditrack Core Database (`meditrack-core-db`)

Core PostgreSQL 15 relational database module for Checklife clinical operations, predictive scheduling, audit compliance, and financial tracking. Built with strict referential integrity, PostgreSQL native enums, analytical views, and optimized composite indexes.

## Schema Layers
- **`001_init_patients_visits.sql`**: `patients` demographics and `visits` / `VISION_AUTO_TELEMETRY` footfall records.
- **`002_departments_staff.sql`**: `departments` and `staff` personnel directory.
- **`003_appointments.sql`**: Clinical scheduling engine (`appointments`).
- **`004_indexes_and_views.sql`**: Foreign key, temporal, and composite indexes plus `view_daily_visit_summary` and `view_department_utilization`.
- **`005_billing_invoices_claims.sql`**: `invoices` (`invoice_status` ENUM) and `claims` (`claim_status` ENUM).
- **`006_audit_logs_and_shift_meta.sql`**: Staff shift capacity metadata and immutable `audit_logs`.
- **`007_v3_2_operational_enhancements.sql`**: Appointment ML risk columns (`department`, `lead_time_days`, `prior_no_show_count`, `sms_reminder_sent`), `operational_toggles`, and `view_daily_appointment_summary`.

## Development Setup & Seeding
To generate fresh 100% synthetic SQL seed files (or apply Alembic migrations when `RUN_ALEMBIC=1`), run from `meditrack-core-db/`:
```bash
python reset_db.py
```

## ERD Diagram
The full ASCII entity-relationship model is located in `docs/erd.md`.
