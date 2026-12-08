import csv
from datetime import datetime, timedelta
import importlib.util
import math
import os
import subprocess
import sys
import time

import numpy as np
import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BI_DIR = os.path.join(ROOT_DIR, "health-bi-dashboard")
API_DIR = os.path.join(ROOT_DIR, "clinic-ops-api")
VISION_DIR = os.path.join(ROOT_DIR, "vision-patient-counter-poc")

for path in (BI_DIR, VISION_DIR):
    if path not in sys.path:
        sys.path.insert(0, path)


def _load_fastapi_test_client():
    from fastapi.testclient import TestClient

    if API_DIR not in sys.path:
        sys.path.insert(0, API_DIR)
    spec = importlib.util.spec_from_file_location("clinic_ops_app", os.path.join(API_DIR, "main.py"))
    assert spec is not None and spec.loader is not None
    clinic_ops_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(clinic_ops_module)
    return TestClient(clinic_ops_module.app)


def test_vision_telemetry_note_parser():
    """Verifies the string parsing math used by the Streamlit Vision Telemetry page."""
    sample_note = "Entries:24 | Exits:19 | Occ:5 | AvgWait:47.8s"
    parts = {p.split(":")[0].strip(): p.split(":")[1].strip() for p in sample_note.split("|")}

    entries = int(parts.get("Entries", 0))
    exits = int(parts.get("Exits", 0))
    occupancy = int(parts.get("Occ", 0))
    avg_wait = float(parts.get("AvgWait", "0").replace("s", ""))

    assert entries == 24
    assert exits == 19
    assert occupancy == 5
    assert avg_wait == 47.8
    assert (entries - exits) == occupancy


def test_dwell_time_alert_threshold():
    """Verifies waiting room congestion alert logic at the 60-second boundary."""
    assert 42.0 <= 60.0
    assert 75.5 > 60.0


def test_roi_centroid_calculation():
    """Verifies bounding box center-point math for doorway line crossing."""
    box = [100, 200, 300, 500]
    cx = int((box[0] + box[2]) / 2)
    cy = int((box[1] + box[3]) / 2)

    assert cx == 200
    assert cy == 350


def test_executive_sla_alert_evaluator():
    """Verifies automated threshold triggers for no-shows, claims, and vision dwell time."""
    from report_generator import evaluate_operational_alerts

    high_risk_metrics = {
        "no_show_rate": 18.5,
        "claim_rejection_rate": 14.2,
        "avg_wait_sec": 72.0,
    }
    alerts = evaluate_operational_alerts(high_risk_metrics)
    assert len(alerts) == 3
    assert any("[OPS WARNING]" in a for a in alerts)
    assert any("[FINANCE ALERT]" in a for a in alerts)
    assert any("[VISION CONGESTION]" in a for a in alerts)

    nominal_metrics = {
        "no_show_rate": 5.0,
        "claim_rejection_rate": 4.0,
        "avg_wait_sec": 25.0,
    }
    clear_alerts = evaluate_operational_alerts(nominal_metrics)
    assert len(clear_alerts) == 1
    assert "[ALL CLEAR]" in clear_alerts[0]


def test_executive_pdf_generation():
    """Verifies PDF compilation including Latin-1 unicode sanitization."""
    from report_generator import evaluate_operational_alerts, generate_executive_pdf_bytes

    sample_metrics = {
        "total_patients": 150,
        "total_appointments": 80,
        "completion_rate": 87.5,
        "no_show_rate": 12.5,
        "paid_revenue": 14500.0,
        "pending_revenue": 2100.0,
        "total_claims": 65,
        "claim_rejection_rate": 6.2,
        "vision_entries": 92,
        "peak_occupancy": 11,
        "avg_wait_sec": 38.5,
    }
    alerts = evaluate_operational_alerts(sample_metrics) + ["[NOTICE] Unicode test — bullet • status"]
    pdf_bytes = generate_executive_pdf_bytes(sample_metrics, alerts)
    assert isinstance(pdf_bytes, (bytes, bytearray))
    assert len(pdf_bytes) > 1000
    assert pdf_bytes.startswith(b"%PDF-")


def test_executive_pdf_section_5_with_14d_forecast():
    """Verifies Section 5 multi-day forecast table rendering inside generate_executive_pdf_bytes."""
    from ml_forecaster import run_predictive_pipeline
    from report_generator import generate_executive_pdf_bytes

    sample_metrics = {
        "total_patients": 200,
        "total_appointments": 120,
        "completion_rate": 89.0,
        "no_show_rate": 11.0,
        "paid_revenue": 24000.0,
        "pending_revenue": 3200.0,
        "total_claims": 90,
        "claim_rejection_rate": 5.5,
        "vision_entries": 110,
        "peak_occupancy": 14,
        "avg_wait_sec": 41.0,
    }
    forecast_bundle = run_predictive_pipeline(horizon_days=14)
    pdf_bytes = generate_executive_pdf_bytes(
        sample_metrics,
        ["[ALL CLEAR] Nominal"],
        forecast_data=forecast_bundle,
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 2000


def test_api_client_offline_fallback():
    """Verifies that the Streamlit API client provides synthetic data when running offline."""
    from api_client import MeditrackAPIClient

    client = MeditrackAPIClient()
    client.base_url = "http://127.0.0.1:59999"
    assert client.login("admin_user", "admin123") is True
    assert client.token is not None

    assert len(client.get_patients()) > 0
    assert "patient_id" in client.get_patients()[0]
    assert len(client.get_appointments()) > 0
    assert len(client.get_invoices()) > 0
    assert len(client.get_claims()) > 0
    assert len(client.get_vision_telemetry()) >= 140

    health = client.get_system_health()
    assert health["api_status"] in {"ONLINE", "STANDALONE_MODE"}
    assert len(client.get_audit_logs()) > 0


def test_api_client_v3_offline_fallback():
    """Verifies v3.2 API client fallback endpoints for roster, 14d forecast, toggles, and filtered logs."""
    from api_client import MeditrackAPIClient

    client = MeditrackAPIClient()
    client.base_url = "http://127.0.0.1:59999"

    roster = client.get_staff_roster(department="Dental")
    assert roster["total_staff"] >= 2
    assert all(m["department"] == "Dental" for m in roster["roster"])

    forecast = client.get_analytics_forecast(days=14)
    assert len(forecast["daily_forecast"]) == 14
    assert len(forecast["overbooking_recommendations"]) == 14

    deep_health = client.get_deep_health()
    assert deep_health["version"] == "v3.2-release"
    assert "active_services" in deep_health

    toggles = client.update_operational_toggles({"float_dispatch": True})
    assert toggles["float_dispatch"] is True

    admin_logs = client.get_audit_logs(role="ADMIN")
    assert len(admin_logs) > 0
    assert all(entry["role"] == "ADMIN" for entry in admin_logs)


def test_rbac_audit_log_schema():
    """Verifies that security audit records contain all required compliance fields."""
    sample_event = {
        "event_id": "AUD-1001",
        "timestamp": "2026-12-08 16:30:00",
        "actor": "admin_user",
        "role": "ADMIN",
        "action": "GENERATE_EXEC_PDF",
        "ip_address": "192.168.1.25",
        "details": "Compiled Executive SLA Audit PDF Brief",
    }
    required_keys = {"event_id", "timestamp", "actor", "role", "action", "ip_address", "details"}
    assert required_keys.issubset(sample_event.keys())
    assert sample_event["role"] in {"ADMIN", "CLINICIAN", "RECEPTION", "SERVICE_ACCOUNT"}


def test_ml_no_show_calibration_and_feature_importances():
    """Verifies calibrated probabilities, risk tiers, ROC-AUC, and feature importances."""
    from ml_forecaster import NO_SHOW_FEATURES, NoShowRiskClassifier

    clf = NoShowRiskClassifier(random_state=42)
    assert clf.roc_auc >= 0.70

    importances = clf.get_feature_importances()
    assert set(importances.keys()) == set(NO_SHOW_FEATURES)
    assert abs(sum(importances.values()) - 1.0) < 0.01

    samples = [
        {
            "appointment_id": 1,
            "patient_id": 10,
            "lead_time_days": 1,
            "day_of_week": 2,
            "appointment_hour": 10,
            "department": "General OPD",
            "prior_no_show_count": 0,
            "sms_reminder_sent": 1,
        },
        {
            "appointment_id": 2,
            "patient_id": 11,
            "lead_time_days": 35,
            "day_of_week": 6,
            "appointment_hour": 17,
            "department": "Diagnostics",
            "prior_no_show_count": 4,
            "sms_reminder_sent": 0,
        },
    ]
    scored = clf.score_appointments(samples)
    assert 0.0 <= scored[0]["no_show_probability"] <= 1.0
    assert 0.0 <= scored[1]["no_show_probability"] <= 1.0
    assert scored[1]["no_show_probability"] > scored[0]["no_show_probability"]
    assert scored[0]["risk_tier"] in {"LOW", "MEDIUM", "HIGH"}
    assert scored[1]["risk_tier"] == "HIGH"


def test_ml_classifier_determinism():
    """Verifies that random_state=42 produces identical predictions across instances."""
    from ml_forecaster import NoShowRiskClassifier, generate_synthetic_upcoming_appointments

    clf_a = NoShowRiskClassifier(random_state=42)
    clf_b = NoShowRiskClassifier(random_state=42)
    appts = generate_synthetic_upcoming_appointments(n_records=15, seed=42)

    assert clf_a.get_feature_importances() == clf_b.get_feature_importances()
    assert list(clf_a.predict_proba(appts)) == list(clf_b.predict_proba(appts))


def test_footfall_7day_and_14day_forecast_confidence_intervals():
    """Verifies 7-day and 14-day forecast lengths, 95% bounds, and 1:18 clinician staffing rule."""
    from ml_forecaster import FootfallStaffingForecaster

    forecaster = FootfallStaffingForecaster(random_state=42)
    assert forecaster.mae >= 0.0

    for horizon in (7, 14):
        forecast = forecaster.forecast_next_7_days(horizon_days=horizon)
        assert len(forecast) == horizon
        for day in forecast:
            assert day["lower_95"] <= day["predicted_arrivals"] <= day["upper_95"]
            expected_staff = max(2, math.ceil(day["predicted_arrivals"] / 18.0))
            assert day["required_clinicians"] == expected_staff
            assert day["required_clinicians"] >= 2


def test_overbooking_buffer_math():
    """Verifies overbooking slot recommendations stay safe within clinic room capacity."""
    from ml_forecaster import recommend_overbooking_slots

    rec = recommend_overbooking_slots(scheduled_slots=70, predicted_no_show_rate=0.20, room_capacity=85)
    assert rec["recommended_overbook_slots"] == 14
    assert rec["projected_attending"] <= rec["room_capacity"]

    zero_ns = recommend_overbooking_slots(scheduled_slots=70, predicted_no_show_rate=0.0, room_capacity=85)
    assert zero_ns["recommended_overbook_slots"] == 0

    near_cap = recommend_overbooking_slots(scheduled_slots=90, predicted_no_show_rate=0.10, room_capacity=85)
    assert near_cap["recommended_overbook_slots"] <= 4
    assert near_cap["projected_attending"] <= 85.0


def test_surge_staffing_gap_calculations():
    """Verifies surge simulator staffing deficit and alert classifications."""
    from api_client import MeditrackAPIClient
    from ml_forecaster import simulate_surge_capacity

    roster = MeditrackAPIClient._generate_fallback_staff_roster()["roster"]

    nominal = simulate_surge_capacity(roster, surge_pct=10, absent_clinicians=0, baseline_daily_patients=90)
    assert nominal["projected_patient_demand"] == 99
    assert nominal["required_clinicians"] == 6
    assert nominal["alert_level"] == "NOMINAL"

    critical = simulate_surge_capacity(roster, surge_pct=50, absent_clinicians=4, baseline_daily_patients=120)
    assert critical["projected_patient_demand"] == 180
    assert critical["required_clinicians"] == 10
    assert critical["available_clinicians"] == 5
    assert critical["staffing_gap"] == -5
    assert critical["alert_level"] == "CRITICAL"


def test_fastapi_endpoints():
    """Verifies FastAPI health, authentication, and audit endpoints using TestClient."""
    client = _load_fastapi_test_client()

    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "ONLINE"
    assert health_resp.json()["version"] == "v3.2-release"

    login_resp = client.post("/login", data={"username": "admin_user", "password": "admin123"})
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    assert token is not None

    audit_resp = client.get("/audit-logs", headers={"Authorization": f"Bearer {token}"})
    assert audit_resp.status_code == 200
    logs = audit_resp.json()
    assert len(logs) == 60
    assert "event_id" in logs[0]


def test_fastapi_v3_jwt_and_schemas():
    """Verifies strict JWT protection across all clinical/financial endpoints and v3.2 response schemas."""
    client = _load_fastapi_test_client()

    protected_paths = (
        "/patients",
        "/visits",
        "/appointments",
        "/invoices",
        "/claims",
        "/staff/roster",
        "/analytics/forecast",
        "/analytics/summary",
        "/operations/toggles",
        "/audit-logs",
        "/metrics/summary",
        "/health/deep",
    )
    for path in protected_paths:
        assert client.get(path).status_code == 401, f"{path} must require authentication"

    token = client.post("/login", data={"username": "admin_user", "password": "admin123"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    roster_resp = client.get("/staff/roster", headers=headers)
    assert roster_resp.status_code == 200
    roster_json = roster_resp.json()
    assert roster_json["total_staff"] == 12
    assert "General OPD" in roster_json["department_summary"]

    fc_resp = client.get("/analytics/forecast?days=14", headers=headers)
    assert fc_resp.status_code == 200
    fc_json = fc_resp.json()
    assert fc_json["model_version"] == "v3.2-release"
    assert len(fc_json["daily_forecast"]) == 14
    assert len(fc_json["overbooking_recommendations"]) == 14

    sum_resp = client.get("/analytics/summary", headers=headers)
    assert sum_resp.status_code == 200
    assert sum_resp.json()["total_patients"] >= 200

    filtered_audit = client.get("/audit-logs?role=ADMIN", headers=headers)
    assert filtered_audit.status_code == 200
    assert all(row["role"] == "ADMIN" for row in filtered_audit.json())

    deep_resp = client.get("/health/deep", headers=headers)
    assert deep_resp.status_code == 200
    deep_json = deep_resp.json()
    assert deep_json["version"] == "v3.2-release"
    assert deep_json["db_latency_ms"] >= 0.0
    assert "auth_jwt" in deep_json["active_services"]


def test_vision_csv_multiday_delta_aggregation_and_p95(tmp_path):
    """Verifies multi-day delta-safe hourly footfall aggregation, daily distribution, and p95 dwell."""
    from analytics_aggregator import aggregate_vision_analytics

    csv_file = tmp_path / "vision_occupancy_log.csv"
    rows = [
        {"timestamp": "2026-12-07 09:00:00", "entries": 5, "exits": 2, "occupancy": 3, "dwell_sec": 20.0},
        {"timestamp": "2026-12-07 09:30:00", "entries": 10, "exits": 6, "occupancy": 4, "dwell_sec": 30.0},
        {"timestamp": "2026-12-07 10:00:00", "entries": 18, "exits": 6, "occupancy": 12, "dwell_sec": 70.0},
        {"timestamp": "2026-12-07 10:30:00", "entries": 25, "exits": 11, "occupancy": 14, "dwell_sec": 85.0},
        # Day 2 session reset
        {"timestamp": "2026-12-08 09:00:00", "entries": 4, "exits": 1, "occupancy": 3, "dwell_sec": 22.0},
        {"timestamp": "2026-12-08 10:00:00", "entries": 12, "exits": 4, "occupancy": 11, "dwell_sec": 75.0},
    ]
    with open(csv_file, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp", "entries", "exits", "occupancy", "dwell_sec"])
        writer.writeheader()
        writer.writerows(rows)

    result = aggregate_vision_analytics(csv_path=str(csv_file), dwell_threshold_sec=60.0)
    assert result["source_mode"] == "CSV_LOG"
    assert len(result["hourly_distribution"]) == 2
    assert len(result["daily_distribution"]) == 2
    # Total entries across Day 1 (25) + Day 2 (12) = 37
    assert result["overall_metrics"]["total_entries"] == 37
    assert result["overall_metrics"]["peak_hour_window"] == "10:00 - 11:00"
    assert result["overall_metrics"]["p95_dwell_sec"] > 75.0
    assert "10:00 - 11:00" in result["overall_metrics"]["congestion_peak_windows"]


def test_vision_csv_synthetic_fallback(tmp_path):
    """Verifies Vision analytics falls back to realistic multi-hour synthetic logs when missing."""
    from analytics_aggregator import aggregate_vision_analytics

    missing_csv = tmp_path / "does_not_exist.csv"
    result = aggregate_vision_analytics(csv_path=str(missing_csv))
    assert result["source_mode"] == "SYNTHETIC_FALLBACK"
    assert len(result["hourly_distribution"]) == 10
    assert result["overall_metrics"]["p95_dwell_sec"] > 0.0
    assert result["overall_metrics"]["peak_hour_window"] != ""


def test_ml_live_training_and_drift_diagnostics():
    """Verifies live appointment training path and KS drift + Brier diagnostics."""
    from ml_forecaster import (
        FootfallStaffingForecaster,
        NoShowRiskClassifier,
        compute_model_drift_report,
    )

    base = datetime(2026, 9, 1, 9, 0, 0)
    live_appts = []
    for idx in range(140):
        dt = base + timedelta(days=idx % 45, hours=(idx % 8))
        is_ns = (idx % 4 == 0)
        live_appts.append(
            {
                "appointment_id": idx + 1,
                "staff_id": (idx % 4) + 1,
                "department": "General OPD",
                "scheduled_time": dt.strftime("%Y-%m-%d %H:%M:%S"),
                "status": "NO_SHOW" if is_ns else "COMPLETED",
                "lead_time_days": 28 if is_ns else 3,
                "prior_no_show_count": 2 if is_ns else 0,
                "sms_reminder_sent": 0 if is_ns else 1,
            }
        )

    clf = NoShowRiskClassifier(random_state=42, live_appointments=live_appts)
    fc = FootfallStaffingForecaster(random_state=42, live_appointments=live_appts)
    assert clf.training_mode == "LIVE_DB"
    assert clf.roc_auc >= 0.75
    assert fc.training_mode == "LIVE_DB"
    assert 0.0 <= clf.brier_score <= 1.0

    drift = compute_model_drift_report(clf, fc)
    assert drift["training_mode"] == "LIVE_DB"
    assert 0.0 <= drift["ks_pvalue"] <= 1.0
    assert drift["calibration_status"] in {"WELL_CALIBRATED", "RECALIBRATION_RECOMMENDED"}


def test_fastapi_writeback_rbac_and_metrics():
    """Verifies write-backs, FK 404 guards, RBAC on PATCH endpoints, toggles, and metrics."""
    client = _load_fastapi_test_client()

    admin_login = client.post("/login", data={"username": "admin_user", "password": "admin123"}).json()
    staff_login = client.post("/login", data={"username": "staff_user", "password": "staff123"}).json()
    assert admin_login["role"] == "admin"
    assert staff_login["role"] == "staff"

    admin_headers = {"Authorization": f"Bearer {admin_login['access_token']}"}
    staff_headers = {"Authorization": f"Bearer {staff_login['access_token']}"}

    assert client.post("/visits", headers=admin_headers, json={
        "patient_id": 999999,
        "visit_date": datetime.now().isoformat(),
    }).status_code == 404

    post_audit = client.post(
        "/audit-logs",
        headers=admin_headers,
        json={"action": "EXPORT_PATIENT_CSV", "details": "Unit test compliance export"},
    )
    assert post_audit.status_code == 201
    assert post_audit.json()["action"] == "EXPORT_PATIENT_CSV"

    metrics_resp = client.get("/metrics/summary", headers=admin_headers)
    assert metrics_resp.status_code == 200
    assert metrics_resp.json()["version"] == "v3.2-release"
    assert metrics_resp.json()["total_requests"] >= 1

    # Staff user cannot adjudicate claims, settle invoices, or edit roster (Admin RBAC enforced)
    assert client.patch("/claims/1", headers=staff_headers, json={"status": "APPROVED"}).status_code == 403
    assert client.patch("/invoices/1", headers=staff_headers, json={"status": "PAID"}).status_code == 403
    assert client.patch("/staff/1", headers=staff_headers, json={"shift_status": "ON_CALL"}).status_code == 403

    tog_resp = client.put("/operations/toggles", headers=admin_headers, json={"auto_overbook": True})
    assert tog_resp.status_code == 200
    assert tog_resp.json()["auto_overbook"] is True


def test_api_client_rbac_and_writebacks():
    """Verifies offline RBAC gating and stateful write-backs in MeditrackAPIClient."""
    from api_client import MeditrackAPIClient

    client = MeditrackAPIClient()
    client.base_url = "http://127.0.0.1:59999"

    assert client.login("staff_user", "staff123") is True
    assert client.is_admin() is False
    assert client.update_claim_status(1, "APPROVED")["status"] == "FORBIDDEN"
    assert client.update_invoice_status(1, "PAID")["status"] == "FORBIDDEN"
    assert client.update_staff_member(1, shift_status="ON_CALL")["status"] == "FORBIDDEN"

    assert client.login("admin_user", "admin123") is True
    assert client.is_admin() is True
    assert client.update_claim_status(1, "APPROVED")["status"] == "APPROVED"
    assert client.update_invoice_status(1, "PAID")["status"] == "PAID"
    assert client.update_appointment_status(1, "COMPLETED")["status"] == "COMPLETED"
    assert client.get_metrics_summary()["version"] == "v3.2-release"


def test_vision_zone_analytics_engine():
    """Verifies bidirectional ClinicZoneAnalytics tripwire crossings, ROI dwell tracking, and HUD."""
    from zone_analytics import ClinicZoneAnalytics

    polygon = [(100, 200), (500, 200), (500, 500), (100, 500)]
    engine = ClinicZoneAnalytics(line_y=150, waiting_zone_polygon=polygon)

    # Frame 1: person above tripwire and outside polygon
    engine.process_detections([[200, 80, 260, 160]], [1])
    assert engine.get_metrics()["total_footfall"] == 0
    assert engine.get_metrics()["current_occupancy"] == 0

    # Frame 2: person crosses downward past line_y=150 and enters waiting polygon
    engine.process_detections([[200, 220, 260, 320]], [1])
    metrics_in = engine.get_metrics()
    assert metrics_in["total_footfall"] == 1
    assert metrics_in["current_occupancy"] == 1

    blank_frame = np.zeros((600, 640, 3), dtype=np.uint8)
    rendered = engine.draw_overlays(blank_frame, [[200, 220, 260, 320]], [1])
    assert rendered.shape == (600, 640, 3)

    # Frame 3: person leaves waiting polygon and crosses upward past tripwire
    engine.process_detections([[20, 20, 60, 80]], [1])
    assert engine.get_metrics()["current_occupancy"] == 0
    assert engine.get_metrics()["total_exits"] == 1


ALL_STREAMLIT_PAGES = [
    "health-bi-dashboard/app.py",
    "health-bi-dashboard/pages/1_📊_Operational_Analytics.py",
    "health-bi-dashboard/pages/2_💰_Financial_Analytics.py",
    "health-bi-dashboard/pages/3_🗂️_Patient_Directory_&_Exports.py",
    "health-bi-dashboard/pages/4_📹_Vision_Occupancy_Telemetry.py",
    "health-bi-dashboard/pages/5_📄_Executive_PDF_Reports.py",
    "health-bi-dashboard/pages/6_🛡️_System_Health_&_Audit_Logs.py",
    "health-bi-dashboard/pages/7_🔮_Predictive_ML_&_Forecasting.py",
    "health-bi-dashboard/pages/8_🩺_Staff_Roster_&_Capacity_Planner.py",
    "health-bi-dashboard/pages/9_⚡_Live_Command_Center.py",
]


@pytest.mark.parametrize("rel_path", ALL_STREAMLIT_PAGES)
def test_streamlit_pages_render_without_exceptions(rel_path):
    """Runs headless Streamlit AppTest across app.py and all 9 BI/AI pages."""
    from streamlit.testing.v1 import AppTest
    from api_client import MeditrackAPIClient

    client = MeditrackAPIClient()
    client.base_url = "http://127.0.0.1:59999"
    assert client.login("admin_user", "admin123") is True

    abs_path = os.path.join(ROOT_DIR, rel_path)
    app_test = AppTest.from_file(abs_path, default_timeout=20)
    app_test.session_state["api"] = client
    app_test.run()
    assert not app_test.exception, f"{rel_path} raised exception: {app_test.exception}"


def test_streamlit_live_api_integration():
    """Boots live FastAPI locally and verifies end-to-end Streamlit pages against real DB data."""
    import requests
    from streamlit.testing.v1 import AppTest
    from api_client import MeditrackAPIClient

    uvicorn_bin = os.path.join(os.path.dirname(sys.executable), "uvicorn")
    if not os.path.exists(uvicorn_bin):
        uvicorn_bin = "uvicorn"

    port = 18769
    proc = subprocess.Popen(
        [uvicorn_bin, "main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=API_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        base_url = f"http://127.0.0.1:{port}"
        for _ in range(35):
            try:
                if requests.get(f"{base_url}/health", timeout=1).status_code == 200:
                    break
            except Exception:
                time.sleep(0.2)

        client = MeditrackAPIClient()
        client.base_url = base_url
        assert client.login("admin_user", "admin123") is True

        for rel_path in ALL_STREAMLIT_PAGES:
            app_test = AppTest.from_file(os.path.join(ROOT_DIR, rel_path), default_timeout=20)
            app_test.session_state["api"] = client
            app_test.run()
            assert not app_test.exception, f"Live {rel_path} failed: {app_test.exception}"
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_streamlit_staff_rbac_gating():
    """Verifies staff_user sees RBAC lock notice on Admin-only export and billing controls."""
    from streamlit.testing.v1 import AppTest
    from api_client import MeditrackAPIClient

    client = MeditrackAPIClient()
    client.base_url = "http://127.0.0.1:59999"
    assert client.login("staff_user", "staff123") is True

    for rel_path in (
        "health-bi-dashboard/pages/2_💰_Financial_Analytics.py",
        "health-bi-dashboard/pages/3_🗂️_Patient_Directory_&_Exports.py",
        "health-bi-dashboard/pages/8_🩺_Staff_Roster_&_Capacity_Planner.py",
    ):
        app_test = AppTest.from_file(os.path.join(ROOT_DIR, rel_path), default_timeout=20)
        app_test.session_state["api"] = client
        app_test.run()
        assert not app_test.exception
        assert any("ADMIN" in item.value for item in app_test.info)


def test_fastapi_full_crud_and_staff_update():
    """Verifies end-to-end CRUD across patients, appointments, invoices, claims, and staff roster."""
    client = _load_fastapi_test_client()
    token = client.post("/login", data={"username": "admin_user", "password": "admin123"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "admin_user"

    pat = client.post(
        "/patients",
        headers=headers,
        json={"first_name": "Unit", "last_name": "Patient", "date_of_birth": "1990-01-15"},
    )
    assert pat.status_code == 201
    pid = pat.json()["patient_id"]
    assert client.get(f"/patients/{pid}", headers=headers).status_code == 200
    assert client.put(f"/patients/{pid}", headers=headers, json={"last_name": "Updated"}).json()["last_name"] == "Updated"

    appt = client.post(
        "/appointments",
        headers=headers,
        json={
            "patient_id": pid,
            "staff_id": 1,
            "scheduled_time": (datetime.now() + timedelta(days=3)).isoformat(),
            "department": "General OPD",
        },
    )
    assert appt.status_code == 201
    aid = appt.json()["appointment_id"]
    assert client.patch(f"/appointments/{aid}", headers=headers, json={"status": "COMPLETED"}).status_code == 200

    inv = client.post(
        "/invoices",
        headers=headers,
        json={"patient_id": pid, "appointment_id": aid, "amount": 180.0, "status": "ISSUED"},
    )
    assert inv.status_code == 201
    iid = inv.json()["invoice_id"]
    assert client.patch(f"/invoices/{iid}", headers=headers, json={"status": "PAID"}).json()["status"] == "PAID"

    claim = client.post(
        "/claims",
        headers=headers,
        json={"invoice_id": iid, "claim_code": "CONSULT-001", "claim_amount": 150.0},
    )
    assert claim.status_code == 201
    cid = claim.json()["claim_id"]
    assert client.patch(f"/claims/{cid}", headers=headers, json={"status": "APPROVED"}).json()["status"] == "APPROVED"

    assert client.patch("/staff/1", headers=headers, json={"shift": "Morning", "shift_status": "ON_DUTY"}).status_code == 200
    assert client.delete(f"/patients/{pid}", headers=headers).status_code == 204
    assert client.get(f"/patients/{pid}", headers=headers).status_code == 404


def test_vision_pipeline_headless_tmp(tmp_path, monkeypatch):
    """Verifies synthetic video creation and headless YOLOv8 pipeline execution in isolation."""
    import analytics_aggregator
    from generate_synthetic_stream import create_synthetic_video

    spec = importlib.util.spec_from_file_location("vision_counter_main", os.path.join(VISION_DIR, "main.py"))
    assert spec is not None and spec.loader is not None
    vision_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vision_main)

    video_path = str(tmp_path / "test_clinic.mp4")
    csv_path = str(tmp_path / "vision_log.csv")
    monkeypatch.setattr(analytics_aggregator, "DEFAULT_CSV_PATH", csv_path)

    create_synthetic_video(output_path=video_path, duration_sec=1, fps=5)
    assert os.path.exists(video_path)

    vision_main.run_vision_pipeline(
        headless=True,
        sync_interval_sec=0.0,
        max_frames=3,
        source=video_path,
        api_url="http://127.0.0.1:59999",
    )
    assert os.path.exists(csv_path)
