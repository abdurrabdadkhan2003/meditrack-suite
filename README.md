# Meditrack Clinical Operations, Predictive ML & AI Vision Suite (`v3.2-release`)

![CI Pipeline](https://github.com/abdurrabdadkhan2003/meditrack-suite/actions/workflows/ci_pipeline.yml/badge.svg)

End-to-end clinical operations, financial analytics, predictive machine learning, and YOLOv8 computer vision waiting-room telemetry platform engineered for **Checklife Health Care Services**. All datasets, credentials, and telemetry streams are strictly synthetic and compliance-safe.

> See [CHANGELOG.md](CHANGELOG.md) for the complete 2-week release history (`v3.0-release` -> `v3.1-release` -> `v3.2-release`).

---

## `v3.2-release` Architecture Diagram

```mermaid
flowchart LR
    DB[("meditrack-db<br/>PostgreSQL 15<br/>(001-007 SQL + ENUMs)")] -->|"SQLAlchemy + Alembic<br/>service_healthy"| API["clinic-ops-api<br/>FastAPI v3.2-release<br/>JWT + RBAC + Write-Backs"]
    VIS["vision-patient-counter-poc<br/>YOLOv8n + OpenCV<br/>14-Day Telemetry + JWT Cache"] -->|"Telemetry Sync & CSV Logs"| API
    VIS -->|"Hourly P95 Dwell & Daily Trends"| BI
    API -->|"Paginated REST + Fallback<br/>service_healthy"| BI["health-bi-dashboard<br/>9-Page Streamlit Portal<br/>7/14d ML Forecaster + PDF"]
    ML["ml_forecaster.py<br/>GradientBoosting + RandomForest<br/>+ Overbooking Optimizer"] --> BI
    PDF["report_generator.py<br/>fpdf2 5-Section Audit Brief"] --> BI
```

## Ecosystem Modules

- **`meditrack-core-db`**: PostgreSQL 15 relational schema (`001`–`007`: `patients`, `visits`, `appointments`, `departments`, `staff`, `invoices`, `claims`, `audit_logs`, `operational_toggles`), PostgreSQL native ENUMs (`invoice_status`, `claim_status`), analytical SQL views, valid Alembic migration tree, and synthetic seed generators.
- **`clinic-ops-api`**: FastAPI REST backend (`v3.2-release`) with strict JWT Bearer auth across all clinical/financial endpoints, Admin/Staff/Clinician RBAC, `X-Request-ID` latency tracking (`GET /metrics/summary`), persisted audit logs (`GET/POST /audit-logs`), persisted operational toggles (`GET/PUT /operations/toggles`), SQL summary (`GET /analytics/summary`), DB-backed clinician roster (`GET /staff/roster`, `PATCH /staff/{staff_id}`), full invoice/claim/appointment write-backs, and dynamic DB-driven `GET /analytics/forecast`.
- **`health-bi-dashboard`**: 9-page Streamlit Business Intelligence & AI portal with paginated API client (`api_client.py`), offline synthetic fallback, live patient registration, invoice settlement & claim adjudication, staff shift editing, live ML drift diagnostics (`brier_score_loss` + `scipy.stats.ks_2samp`), 7/14-day forecasting, and Latin-1-safe 5-section executive PDF compilation (`report_generator.py`).
- **`vision-patient-counter-poc`**: Ultralytics YOLOv8n + OpenCV bidirectional doorway tripwire & polygonal waiting-room ROI engine (`zone_analytics.py`) with stale-track pruning, JWT-cached `--headless` periodic API/CSV sync (`main.py`), and `analytics_aggregator.py` for multi-day delta-safe hourly footfall, 14-day occupancy trends, and P95 dwell analytics.
- **`meditrack-platform`**: Hardened Docker Compose orchestration with dedicated Dockerfiles and healthchecks across all services (`meditrack-db` -> `clinic-ops-api` -> `health-bi-dashboard`, plus optional `--profile vision` worker) and live Postgres + FastAPI E2E integration tests in CI.

---

## 9-Page Streamlit BI & AI Portal Index

| # | Page File | Capabilities |
|---|-----------|--------------|
| **1** | `1_📊_Operational_Analytics.py` | 7/14/30-day & department-filtered appointment throughput and status distribution |
| **2** | `2_💰_Financial_Analytics.py` | Collected vs. pending revenue, invoice settlement, procedure billing codes, RBAC claim adjudication |
| **3** | `3_🗂️_Patient_Directory_&_Exports.py` | New patient intake (`POST /patients`), searchable patient registry, and RBAC CSV compliance exports |
| **4** | `4_📹_Vision_Occupancy_Telemetry.py` | Live YOLOv8 occupancy, dwell-time SLA alerts, live-stream hourly footfall & 14-day P95 trends |
| **5** | `5_📄_Executive_PDF_Reports.py` | 5-section board-ready `fpdf2` PDF brief with selectable 7-day or 14-day ML forecast table |
| **6** | `6_🛡️_System_Health_&_Audit_Logs.py` | Backend latency percentiles, persisted audit metrics, RBAC audit charts, and CSV audit exports |
| **7** | `7_🔮_Predictive_ML_&_Forecasting.py` | ROC-AUC/Brier/MAE KPIs, 14-day actuals vs. 7/14-day 95% CI forecast, feature importances, live intervention write-backs |
| **8** | `8_🩺_Staff_Roster_&_Capacity_Planner.py` | Shift coverage heatmap, utilization gauges, forecast-driven Surge Simulator, Admin shift editor |
| **9** | `9_⚡_Live_Command_Center.py` | Unified executive war room: live occupancy, API latency, SLA alerts, DB-persisted operational toggles |

---

## Production Handoff Runbook

### 1. One-Command Developer CLI (`Makefile`)

```bash
make lint       # Run Flake8 syntax, complexity (<=10), and style audit
make test       # Execute full Pytest unit, schema, AppTest & integration suite
make coverage   # Run Pytest with terminal line-by-line coverage report
make build      # Build Docker Compose images for all services
make up         # Launch full stack (PostgreSQL 15 -> FastAPI -> Streamlit)
make down       # Stop and remove running Docker Compose containers
make clean      # Remove __pycache__, .pytest_cache, .coverage, and *.pyc artifacts
make dashboard  # Launch Streamlit BI portal standalone (synthetic fallback enabled)
make vision     # Launch YOLOv8 computer vision pipeline locally
make logs       # Tail live Docker Compose container logs
```

### 2. Default Synthetic Credentials

- **Admin**: `admin_user` / `admin123`
- **Staff**: `staff_user` / `staff123`
- **Clinician**: `clinician_user` / `clinician123`
