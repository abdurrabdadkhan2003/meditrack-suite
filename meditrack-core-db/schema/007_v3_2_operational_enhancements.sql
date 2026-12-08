-- v3.2 Operational & Predictive ML Schema Enhancements
-- Adds clinical scheduling risk features to appointments, analytical views, and persisted war-room toggles.

ALTER TABLE appointments ADD COLUMN IF NOT EXISTS department VARCHAR(100) NOT NULL DEFAULT 'General OPD';
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS lead_time_days INTEGER NOT NULL DEFAULT 7;
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS prior_no_show_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS sms_reminder_sent BOOLEAN NOT NULL DEFAULT TRUE;

CREATE INDEX IF NOT EXISTS idx_appointments_department ON appointments(department);
CREATE INDEX IF NOT EXISTS idx_appointments_status_time ON appointments(status, scheduled_time);

-- Persisted Command Center operational control toggles
CREATE TABLE IF NOT EXISTS operational_toggles (
    toggle_key VARCHAR(64) PRIMARY KEY,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_by VARCHAR(80) NOT NULL DEFAULT 'system',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Analytical View: Daily Appointment & Department Throughput Summary
CREATE OR REPLACE VIEW view_daily_appointment_summary AS
SELECT
    DATE(a.scheduled_time) AS appt_day,
    a.department,
    COUNT(a.appointment_id) AS total_appointments,
    COUNT(CASE WHEN a.status = 'COMPLETED' THEN 1 END) AS completed_appointments,
    COUNT(CASE WHEN a.status = 'NO_SHOW' THEN 1 END) AS no_shows,
    COUNT(CASE WHEN a.status = 'SCHEDULED' THEN 1 END) AS scheduled_appointments
FROM appointments a
GROUP BY DATE(a.scheduled_time), a.department
ORDER BY appt_day DESC, a.department ASC;
