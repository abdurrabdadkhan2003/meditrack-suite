import os
import sys

import pandas as pd
import plotly.express as px
import streamlit as st

from report_generator import evaluate_operational_alerts

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VISION_DIR = os.path.join(ROOT_DIR, "vision-patient-counter-poc")
if os.path.isdir(VISION_DIR) and VISION_DIR not in sys.path:
    sys.path.insert(0, VISION_DIR)

try:
    from analytics_aggregator import aggregate_vision_dataframe  # noqa: E402
except ImportError:
    aggregate_vision_dataframe = None

st.set_page_config(page_title="Live Command Center", page_icon="⚡", layout="wide")

if "api" not in st.session_state or not st.session_state.api.token:
    st.warning("⚠️ Authentication required. Please log in from the main page.")
    st.stop()

api = st.session_state.api

st.title("⚡ Executive Live Command Center")
st.markdown(
    "Single-pane-of-glass operational war room unifying live YOLOv8 occupancy, "
    "FastAPI latency telemetry, SLA breach monitors, and persisted rapid-response controls."
)

with st.spinner("Synchronizing war-room telemetry..."):
    deep_health = api.get_deep_health()
    metrics_summary = api.get_metrics_summary()
    vision_logs = api.get_vision_telemetry()
    appointments = api.get_appointments()
    claims = api.get_claims()
    persisted_toggles = api.get_operational_toggles()

df_vis = pd.DataFrame(vision_logs)
if not df_vis.empty:
    df_vis["timestamp"] = pd.to_datetime(df_vis["timestamp"], errors="coerce")
    df_vis = df_vis.dropna(subset=["timestamp"]).sort_values("timestamp")

if df_vis.empty:
    latest_occ = 0
    latest_wait = 0.0
    vision_agg = {
        "overall_metrics": {"p95_dwell_sec": 0.0, "congestion_peak_windows": []},
        "hourly_distribution": [],
    }
else:
    latest_vis = df_vis.iloc[-1]
    latest_occ = int(latest_vis["occupancy"])
    latest_wait = float(latest_vis["avg_wait_sec"])
    if aggregate_vision_dataframe is not None:
        vision_agg = aggregate_vision_dataframe(df_vis, source_mode="LIVE_TELEMETRY")
    else:
        p95_val = round(float(df_vis["avg_wait_sec"].quantile(0.95)), 1)
        df_vis["hour_label"] = df_vis["timestamp"].dt.strftime("%H:00")
        hourly_df = (
            df_vis.groupby("hour_label", as_index=False)
            .agg(
                avg_occupancy=("occupancy", "mean"),
                p95_dwell_sec=("avg_wait_sec", lambda s: round(float(s.quantile(0.95)), 1)),
            )
        )
        vision_agg = {
            "overall_metrics": {"p95_dwell_sec": p95_val, "congestion_peak_windows": []},
            "hourly_distribution": hourly_df.to_dict(orient="records"),
        }

df_appts = pd.DataFrame(appointments)
df_claims = pd.DataFrame(claims)

total_appts = len(df_appts)
no_show_appts = int((df_appts["status"] == "NO_SHOW").sum()) if not df_appts.empty else 0
rejected_claims = int((df_claims["status"] == "REJECTED").sum()) if not df_claims.empty else 0

sla_metrics = {
    "no_show_rate": (no_show_appts / total_appts * 100.0) if total_appts > 0 else 0.0,
    "claim_rejection_rate": (rejected_claims / len(df_claims) * 100.0) if not df_claims.empty else 0.0,
    "avg_wait_sec": latest_wait,
}
alerts = evaluate_operational_alerts(sla_metrics)

# --- Row 1: War-Room Telemetry KPIs ---
col1, col2, col3, col4 = st.columns(4)
col1.metric("Live YOLOv8 Occupancy", f"{latest_occ} Patients")
col2.metric("P95 Waiting Dwell Time", f"{vision_agg['overall_metrics']['p95_dwell_sec']:.1f}s")
col3.metric(
    "API Latency / P95",
    f"{deep_health.get('api_latency_ms', 0.0)} ms",
    f"P95: {metrics_summary.get('p95_latency_ms', 0.0)} ms ({deep_health.get('version', 'v3.2-release')})",
)
col4.metric("Database Health", deep_health.get("db_status", "SYNTHETIC_REPLICA_ACTIVE"))

st.markdown("---")

# --- Row 2: Active SLA Breach Alerts & Persisted Quick-Action Toggles ---
left_col, right_col = st.columns([3, 2])

with left_col:
    st.subheader("🚨 Active SLA Breach & Threshold Monitor")
    for alert in alerts:
        if "ALL CLEAR" in alert:
            st.success(alert)
        else:
            st.error(alert)

    peak_windows = vision_agg["overall_metrics"].get("congestion_peak_windows", [])
    if peak_windows:
        st.info(f"Peak Vision Congestion Windows Detected: {', '.join(peak_windows[:4])}")

with right_col:
    st.subheader("🎛️ Quick-Action Operational Toggles")
    new_auto = st.toggle(
        "Enable Automated Overbooking Buffer",
        value=bool(persisted_toggles.get("auto_overbook", True)),
    )
    new_sms = st.toggle(
        "Activate 24h High-Risk SMS Escalation",
        value=bool(persisted_toggles.get("sms_escalation", True)),
    )
    new_float = st.toggle(
        "Dispatch On-Call Float Clinician",
        value=bool(persisted_toggles.get("float_dispatch", False)),
    )

    desired = {
        "auto_overbook": new_auto,
        "sms_escalation": new_sms,
        "float_dispatch": new_float,
    }
    current = {
        "auto_overbook": bool(persisted_toggles.get("auto_overbook", True)),
        "sms_escalation": bool(persisted_toggles.get("sms_escalation", True)),
        "float_dispatch": bool(persisted_toggles.get("float_dispatch", False)),
    }
    if desired != current:
        api.update_operational_toggles(desired)
        st.rerun()

    st.caption(
        f"Last updated by `{persisted_toggles.get('updated_by', 'system')}` "
        f"at `{persisted_toggles.get('updated_at', '')}`"
    )
    if st.button("🔄 Refresh War-Room Telemetry", width="stretch"):
        st.rerun()

st.markdown("---")

# --- Row 3: Live Occupancy Pulse & Hourly Congestion Breakdown ---
c1, c2 = st.columns(2)

with c1:
    st.subheader("Live Waiting Room Occupancy Pulse")
    if not df_vis.empty:
        fig_occ = px.area(
            df_vis,
            x="timestamp",
            y="occupancy",
            labels={"timestamp": "Timestamp", "occupancy": "Patients in Waiting ROI"},
            template="plotly_white",
            color_discrete_sequence=["#1976d2"],
        )
        st.plotly_chart(fig_occ, use_container_width=True)
    else:
        st.info("No occupancy stream data available.")

with c2:
    st.subheader("Hourly Vision Dwell-Time P95 Profile")
    if vision_agg["hourly_distribution"]:
        df_hourly = pd.DataFrame(vision_agg["hourly_distribution"])
        fig_p95 = px.bar(
            df_hourly,
            x="hour_label",
            y="p95_dwell_sec",
            color="avg_occupancy",
            labels={"hour_label": "Hour Window", "p95_dwell_sec": "P95 Dwell Time (s)", "avg_occupancy": "Avg Occ"},
            template="plotly_white",
            color_continuous_scale="YlOrRd",
        )
        fig_p95.add_hline(y=60, line_dash="dash", line_color="red", annotation_text="60s SLA Limit")
        st.plotly_chart(fig_p95, use_container_width=True)
    else:
        st.info("No hourly dwell-time metrics available.")
