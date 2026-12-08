# Changelog

All notable engineering and operational updates to the Meditrack Suite are documented in this file.

## `v3.2-release` (Week 2 Update: 2026-12-08)
### Added
- **14-Day Rolling Forecast Horizon & Live DB Alignment**: Added configurable 7-day / 14-day forecasting across `GET /analytics/forecast?days=14`, `ml_forecaster.py`, Page 5 PDF briefs, and Page 7 charts.
- **SQL-Aggregated Executive Summary Endpoint**: Added `GET /analytics/summary` computing exact patient, appointment, invoice, and claim KPIs directly in SQL without pagination truncation.
- **Persisted Command Center Operational Toggles**: Added `operational_toggles` schema (`007_v3_2_operational_enhancements.sql`) and `GET/PUT /operations/toggles` endpoints persisted across sessions.
- **Full Billing & Roster Write-Backs**: Added `POST /invoices`, `PATCH /invoices/{invoice_id}` (invoice settlement), `POST /claims`, and Admin-only `PATCH /staff/{staff_id}` shift/capacity assignment endpoints with Streamlit UI controls on Pages 2, 3, and 8.
- **Patient Intake Form**: Added `POST /patients` registration workflow directly inside Page 3 (`Patient Directory & Exports`).
- **Two-Week Refreshed Telemetry & Clinical Data**: Rolled all synthetic seeds, 14-day `VISION_AUTO_TELEMETRY` streams, 14-day CSV logs, and upcoming 14-day appointment schedules forward with correlated no-show risk features (`LIVE_DB` ROC-AUC >= `0.77`, `WELL_CALIBRATED` Brier score).

### Fixed
- **Live Vision Telemetry Parity (Pages 4 & 9)**: Eliminated local CSV vs. live API telemetry mismatch by aggregating hourly footfall and P95 dwell analytics directly from the live telemetry dataframe via `aggregate_vision_dataframe`.
- **Interactive UI State Refresh**: Added `st.rerun()` after claim adjudication, invoice settlement, patient registration, staff roster updates, and appointment status actions.
- **Latin-1 PDF Safety & Page Numbering**: Added Latin-1 character normalization and `Page X/Y` footer numbering in `report_generator.py`.
- **Live DB Footfall Filtering**: Excluded sparse future `SCHEDULED` bookings from historical daily arrival training windows to prevent artificial KS drift alerts.

---

## `v3.1-release` (Week 1 Update: 2026-12-03)
### Added
- **Full Endpoint JWT Security & RBAC Hardening**: Enforced `Depends(auth.get_current_user)` on all clinical, visit, appointment, invoice, claim, and patient routes (`/health` and `/login` remain public), added `GET /auth/me`, `clinician_user` role support, CORS middleware, and `X-Request-ID` tracing.
- **Alembic & Database Integrity Repairs**: Corrected `meditrack-core-db/alembic/env.py` placement, added `script.py.mako` and `002_v3_2_operational_schema.py`, fixed `reset_db.py`, aligned SQL seed departments with API/ML domains, and replaced placeholder schema tests with DDL/Alembic integrity verification.
- **Containerized Vision Worker**: Added `vision-patient-counter-poc/Dockerfile` with `opencv-python-headless` and updated `meditrack-platform/docker-compose.yml`.

### Fixed
- **PostgreSQL ENUM & Foreign Key Alignment**: Updated `Invoice.status` and `Claim.status` SQLAlchemy models to native SQLAlchemy `Enum` types (`invoice_status`, `claim_status`), added explicit `ForeignKey` constraints in `models.py`, added `IntegrityError` -> `409 Conflict` handler, and pre-checked FK references so missing IDs return `404` instead of `500`.
- **Multi-Day Vision CSV Aggregation Bug**: Replaced cross-day `max - min` grouping in `analytics_aggregator.py` with per-sample counter-reset-aware deltas before hourly grouping, preventing over-counting across multi-day logs.
- **Vision Edge Client Hardening**: Fixed relative model/video path resolution, added JWT token caching (`VisionAPISession`) instead of re-logging in on every sync, added bidirectional tripwire exits, and added stale track TTL pruning in `zone_analytics.py`.
- **Strict CI Enforcement**: Removed `--exit-zero` from Flake8 complexity/style checks in `.github/workflows/ci_pipeline.yml`.

---

## `v3.0-release` (2026-11-29)
- Initial release of predictive ML (`NoShowRiskClassifier`, `FootfallStaffingForecaster`), 9-page Streamlit BI portal, RBAC audit logs, YOLOv8 waiting-room telemetry, and Postgres + FastAPI E2E CI.
