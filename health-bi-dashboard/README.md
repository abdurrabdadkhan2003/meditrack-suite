# Checklife Health BI Dashboard (`health-bi-dashboard`)

Interactive 9-page Business Intelligence & Predictive AI portal (`v3.2-release`) built with Streamlit, Pandas, Plotly, scikit-learn, and `fpdf2`. Connects to `clinic-ops-api` via JWT authentication with full offline synthetic fallback.

## Key Capabilities
- **JWT Security & RBAC Gateway**: Role-protected views and admin-gated clinical/financial write-backs.
- **Operational & Financial Analytics**: 7/14/30-day clinic throughput, department breakdowns, invoice settlement, and claim adjudication.
- **Patient Directory & Intake**: Live patient registration (`POST /patients`), search, and RBAC-guarded compliance CSV exports.
- **Computer Vision Telemetry**: YOLOv8 waiting-room occupancy, hourly footfall distribution, P95 dwell analytics, and 14-day trends.
- **Predictive ML & Capacity Planning**: Calibrated no-show risk scoring, 7/14-day arrivals forecasting, overbooking buffers, and What-If surge simulation.
- **Executive PDF & Command Center**: Board-ready 5-section `fpdf2` audit briefs and persisted war-room toggles.

## Run Locally
```bash
pip install -r requirements.txt
streamlit run app.py
```
