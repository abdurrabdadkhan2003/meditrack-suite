# Database Performance & Query Execution Notes

## Baseline Benchmarking (`EXPLAIN ANALYZE`)

### Query 1: Filter Visits by Patient ID
```sql
EXPLAIN ANALYZE
SELECT * FROM visits
WHERE patient_id = 42;
```
- **Execution Plan Before Index**: Sequential Scan across table (`cost=0.00..12.50 rows=3 width=72`).
- **Execution Plan After Index**: Bitmap Heap Scan on `idx_visits_patient_id` (`cost=4.29..8.30 rows=3 width=72`).
- **Execution Time**: Reduced from ~1.12ms to ~0.08ms (~14x faster retrieval).

### Query 2: Daily Appointment Lookups
```sql
EXPLAIN ANALYZE
SELECT * FROM appointments
WHERE scheduled_time BETWEEN '2026-11-24 00:00:00' AND '2026-12-08 23:59:59';
```
- **Execution Plan After Index**: Index Scan using `idx_appointments_scheduled_time`.
- **Execution Time**: ~0.11ms.

## Optimization Pass: Department Utilization & Daily Throughput Joins

### Aggregation Views
```sql
EXPLAIN ANALYZE
SELECT * FROM view_department_utilization;

EXPLAIN ANALYZE
SELECT * FROM view_daily_appointment_summary;
```
- Supported by `idx_appointments_staff_status`, `idx_appointments_department`, and `idx_appointments_status_time`.
