# Meditrack Clinical Operations, Predictive ML & AI Vision Suite (`v3.0-release`)

![CI Pipeline](https://github.com/abdurrabdadkhan2003/meditrack-suite/actions/workflows/ci_pipeline.yml/badge.svg)

End-to-end clinical operations, financial analytics, predictive machine learning, and YOLOv8 computer vision waiting-room telemetry platform engineered for **Checklife Health Care Services**. All datasets, credentials, and telemetry streams are strictly synthetic and compliance-safe.

---

## `v3.0-release` Architecture Diagram

```mermaid
flowchart LR
    DB[("meditrack-db<br/>PostgreSQL 15<br/>(pg_isready healthcheck)")] -->|"SQLAlchemy + Alembic<br/>service_healthy"| API["clinic-ops-api<br/>FastAPI v3.0-release<br/>JWT + RBAC + /health/deep"]
    VIS["vision-patient-counter-poc<br/>YOLOv8n + OpenCV<br/>analytics_aggregator.py"] -->|"Telemetry Sync & CSV Logs"| API
    VIS -->|"Hourly P95 Dwell Analytics"| BI
    API -->|"REST + Timeout Synthetic Fallback<br/>service_healthy"| BI["health-bi-dashboard<br/>9-Page Streamlit Portal<br/>ML Forecaster + PDF Engine"]
    ML["ml_forecaster.py<br/>GradientBoosting + RandomForest<br/>+ Overbooking Optimizer"] --> BI
    PDF["report_generator.py<br/>fpdf2 5-Section Audit Brief"] --> BI
```

## Ecosystem Modules

- **`meditrack-core-db`**: PostgreSQL 15 relational schema (`patients`, `visits`, `appointments`, `departments`, `staff`, `invoices`, `claims`, `audit_logs`), analytical SQL views, Alembic migrations, and synthetic seed generators.
- **`clinic-ops-api`**: FastAPI REST backend (`v3.0-release`) with JWT Bearer authentication, RBAC guards, request latency percentile tracking (`GET /metrics/summary`), persisted audit logs (`GET/POST /audit-logs`), DB-backed clinician roster (`GET /staff/roster`), two-way write-backs (`PATCH /appointments/{appointment_id}`, `PATCH /claims/{claim_id}`), and `GET /health/deep` / `GET /analytics/forecast`.
- **`health-bi-dashboard`**: 9-page Streamlit Business Intelligence & AI portal with automatic offline synthetic fallback (`api_client.py`), RBAC-gated admin actions, live ML drift diagnostics (`brier_score_loss` + `scipy.stats.ks_2samp`), and 5-section executive PDF compilation (`report_generator.py`).
- **`vision-patient-counter-poc`**: Ultralytics YOLOv8n + OpenCV doorway tripwire & polygonal waiting-room ROI engine (`zone_analytics.py`), CLI `--headless` periodic API/CSV sync (`main.py`), and `analytics_aggregator.py` for hourly footfall distributions, 95th-percentile dwell times, and congestion peak windows.
- **`meditrack-platform`**: Hardened Docker Compose orchestration with healthchecks across all services (`meditrack-db` -> `clinic-ops-api` -> `health-bi-dashboard`, plus optional `--profile vision` worker) and live Postgres + FastAPI E2E integration tests in CI.

---

## 9-Page Streamlit BI & AI Portal Index

| # | Page File | Capabilities |
|---|-----------|--------------|
| **1** | `1_📊_Operational_Analytics.py` | 7-day appointment volume, completion rates, and status distribution |
| **2** | `2_💰_Financial_Analytics.py` | Collected vs. pending revenue, procedure billing codes, claim adjudication |
| **3** | `3_🗂️_Patient_Directory_&_Exports.py` | Searchable patient registry and one-click CSV compliance exports |
| **4** | `4_📹_Vision_Occupancy_Telemetry.py` | Live YOLOv8 occupancy, dwell-time SLA alerts, hourly footfall & P95 dwell charts |
| **5** | `5_📄_Executive_PDF_Reports.py` | 5-section board-ready `fpdf2` PDF brief with embedded 7-day ML forecast table |
| **6** | `6_🛡️_System_Health_&_Audit_Logs.py` | Backend telemetry, RBAC audit visualizations, and filterable CSV audit exports |
| **7** | `7_🔮_Predictive_ML_&_Forecasting.py` | ROC-AUC/MAE KPIs, 14-day actual vs. 7-day 95% CI forecast, feature importances, intervention queue |
| **8** | `8_🩺_Staff_Roster_&_Capacity_Planner.py` | Department shift coverage heatmap, utilization gauges, What-If Surge & Shift Simulator |
| **9** | `9_⚡_Live_Command_Center.py` | Unified executive war room: live occupancy, API latency, SLA alerts, operational toggles |

---

## Predictive ML Model Specifications (`health-bi-dashboard/ml_forecaster.py`)

1. **Appointment No-Show Risk Classifier (`NoShowRiskClassifier`)**:
   - **Algorithm**: `GradientBoostingClassifier(random_state=42)` wrapped with `CalibratedClassifierCV(method="sigmoid", cv=3)`.
   - **Features**: `lead_time_days`, `day_of_week`, `appointment_hour`, `department`, `prior_no_show_count`, `sms_reminder_sent`.
   - **Outputs**: Calibrated no-show probability (`[0.0, 1.0]`), `LOW` / `MEDIUM` / `HIGH` risk tiers, recommended outreach interventions, `roc_auc`, and normalized `get_feature_importances()`.
2. **7-Day Footfall & Staffing Forecaster (`FootfallStaffingForecaster`)**:
   - **Algorithm**: `RandomForestRegressor(n_estimators=100, random_state=42)` with cyclical day-of-week (`sin`/`cos`), weekend indicator, trend index, and 7-day rolling mean.
   - **Outputs**: Daily predicted arrivals, 95% confidence bounds (`[lower_95, upper_95]`) via tree variance + residual error and `scipy.stats.norm.ppf(0.975)`, peak-hour congestion windows, `mae`, and required clinicians (`1:18` ratio, minimum `2`).
3. **Overbooking & Slot Optimization Recommender (`recommend_overbooking_slots`)**:
   - Computes safe daily overbooking buffer slots from expected no-shows without exceeding clinic room capacity (`expected_attending + recommended_overbook_slots <= room_capacity`).

---

## Production Handoff Runbook

### 1. One-Command Developer CLI (`Makefile`)

```bash
make lint       # Run Flake8 syntax, complexity (<=10), and style audit
make test       # Execute full Pytest unit & integration test suite
make coverage   # Run Pytest with terminal line-by-line coverage report
make build      # Build Docker Compose images for all services
make up         # Launch full stack (PostgreSQL 15 -> FastAPI -> Streamlit)
make down       # Stop and remove running Docker Compose containers
make clean      # Remove __pycache__, .pytest_cache, .coverage, and *.pyc artifacts
make dashboard  # Launch Streamlit BI portal standalone (synthetic fallback enabled)
make vision     # Launch YOLOv8 computer vision pipeline locally
make logs       # Tail live Docker Compose container logs
```

### 2. Healthcheck Startup Ordering (`meditrack-platform/docker-compose.yml`)

1. **`meditrack-db`** starts first and passes `pg_isready -U postgres -d meditrack_dev`.
2. **`clinic-ops-api`** waits on `meditrack-db` (`condition: service_healthy`) and exposes `http://localhost:8000/health` (and JWT-protected `/health/deep`).
3. **`health-bi-dashboard`** waits on `clinic-ops-api` (`condition: service_healthy`) and serves the 9-page BI portal at `http://localhost:8501`.

### 3. Default Synthetic Credentials

- **Admin**: `admin_user` / `admin123`
- **Staff**: `staff_user` / `staff123`
