# Meditrack Core Relational Entity-Relationship Diagram

```text
+-----------------------+          +---------------------------+
|       patients        |          |          visits           |
+-----------------------+          +---------------------------+
| patient_id (PK, Int)  |<---+---->| visit_id (PK, Int)        |
| first_name (VarChar)  |    |     | patient_id (FK, Int)      |
| last_name (VarChar)   |    |     | visit_date (Timestamp)    |
| date_of_birth (Date)  |    |     | reason_for_visit (VarChar)|
| contact_number (Var)  |    |     | notes (Text)              |
| created_at (Timestamp)|    |     +---------------------------+
+-----------------------+    |
                             |     +---------------------------+
+-----------------------+    |     |       appointments        |
|     departments       |    |     +---------------------------+
+-----------------------+    +---->| appointment_id (PK, Int)  |
| department_id (PK)    |<---+     | patient_id (FK, Int)      |
| name (Unique)         |    |     | staff_id (FK, Int)        |<---+
| description (Text)    |    |     | scheduled_time (TS)       |    |
+-----------------------+    |     | status (VarChar)          |    |
                             |     | department (VarChar)      |    |
+-----------------------+    |     | lead_time_days (Int)      |    |
|         staff         |    |     | prior_no_show_count (Int) |    |
+-----------------------+    |     | sms_reminder_sent (Bool)  |    |
| staff_id (PK, Int)    |----+-----+---------------------------+    |
| department_id (FK)    |----+                                      |
| first_name, last_name |                                           |
| role, email (Unique)  |          +---------------------------+    |
| shift, shift_status   |          |         invoices          |    |
| max_capacity (Int)    |          +---------------------------+    |
+-----------------------+          | invoice_id (PK, Int)      |<---+
                                   | patient_id (FK, Int)      |    |
+-----------------------+          | appointment_id (FK, Int)  |----+
|      audit_logs       |          | amount (Numeric)          |
+-----------------------+          | status (invoice_status)   |
| audit_id (PK, Int)    |          | issued_date, paid_date    |
| event_id (Unique)     |          +-------------+-------------+
| timestamp, actor, role|                        |
| action, ip_address    |                        v
| details (Text)        |          +---------------------------+
+-----------------------+          |          claims           |
                                   +---------------------------+
+-----------------------+          | claim_id (PK, Int)        |
|  operational_toggles  |          | invoice_id (FK, Int)      |
+-----------------------+          | claim_code (VarChar)      |
| toggle_key (PK)       |          | claim_amount (Numeric)    |
| enabled (Boolean)     |          | status (claim_status)     |
| updated_by, updated_at|          | submission_date           |
+-----------------------+          | adjudicated_date          |
                                   +---------------------------+
```
