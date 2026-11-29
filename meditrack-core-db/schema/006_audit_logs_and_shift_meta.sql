-- Shift metadata columns on staff table for live roster & capacity planning
ALTER TABLE staff ADD COLUMN IF NOT EXISTS shift VARCHAR(20) NOT NULL DEFAULT 'Morning';
ALTER TABLE staff ADD COLUMN IF NOT EXISTS shift_status VARCHAR(20) NOT NULL DEFAULT 'ON_DUTY';
ALTER TABLE staff ADD COLUMN IF NOT EXISTS max_capacity INTEGER NOT NULL DEFAULT 18;

-- Immutable security and operational audit trail table
CREATE TABLE IF NOT EXISTS audit_logs (
    audit_id SERIAL PRIMARY KEY,
    event_id VARCHAR(32) NOT NULL UNIQUE,
    timestamp TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actor VARCHAR(80) NOT NULL,
    role VARCHAR(40) NOT NULL,
    action VARCHAR(80) NOT NULL,
    ip_address VARCHAR(64) DEFAULT '127.0.0.1',
    details TEXT
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_role ON audit_logs(role);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON audit_logs(action);
CREATE INDEX IF NOT EXISTS idx_audit_logs_timestamp ON audit_logs(timestamp DESC);
