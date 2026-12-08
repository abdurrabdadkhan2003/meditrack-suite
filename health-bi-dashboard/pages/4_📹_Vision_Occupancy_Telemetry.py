import os
import sys

import pandas as pd
import plotly.express as px
import streamlit as st

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VISION_DIR = os.path.join(ROOT_DIR, "vision-patient-counter-poc")
if os.path.isdir(VISION_DIR) and VISION_DIR not in sys.path:
    sys.path.insert(0, VISION_DIR)

try:
    from analytics_aggregator import aggregate_vision_analytics, aggregate_vision_dataframe
except ImportError:
    aggregate_vision_analytics = None
    aggregate_vision_dataframe = None

st.set_page_config(page_title="Vision Telemetry", page_icon="📹", layout="wide")

if "api" not in st.session_state or not st.session_state.api.token:
    st.warning("⚠️ Authentication required. Please log in from the main page.")
    st.stop()

api = st.session_state.api

st.title("📹 Computer Vision Waiting Room Telemetry")
st.markdown(
    "Live footfall, doorway line-crossing counts, and polygonal ROI dwell-time metrics "
    "streamed from `vision-patient-counter-poc` (YOLOv8)."
)

with st.spinner("Syncing YOLOv8 telemetry stream..."):
    telemetry_data = api.get_vision_telemetry()

if not telemetry_data:
    st.info("No waiting-room vision telemetry snapshots received yet.")
    st.stop()

df_vis = pd.DataFrame(telemetry_data)
df_vis["timestamp"] = pd.to_datetime(df_vis["timestamp"], errors="coerce")
df_vis = df_vis.dropna(subset=["timestamp"]).sort_values("timestamp")

if df_vis.empty:
    st.info("No valid telemetry timestamps available.")
    st.stop()

if aggregate_vision_dataframe is not None:
    agg = aggregate_vision_dataframe(df_vis, source_mode="LIVE_TELEMETRY")
elif aggregate_vision_analytics is not None:
    agg = aggregate_vision_analytics()
else:
    agg = None

latest = df_vis.iloc[-1]
peak_occ = int(df_vis["occupancy"].max())
overall_avg_wait = float(df_vis["avg_wait_sec"].mean())
total_entries_display = (
    agg["overall_metrics"]["total_entries"] if agg else int(latest["entries"])
)

# --- Row 1: Live Vision KPIs ---
col1, col2, col3, col4 = st.columns(4)
col1.metric("Live Waiting Room Occupancy", f"{int(latest['occupancy'])} Patients")
col2.metric("Peak Occupancy Recorded", f"{peak_occ} Patients")
col3.metric("Cumulative Clinic Entries", int(total_entries_display))
col4.metric("Mean Waiting Dwell Time", f"{overall_avg_wait:.1f}s")

if latest["avg_wait_sec"] > 60:
    st.error(
        f"🚨 Congestion Alert: Current average wait time ({latest['avg_wait_sec']}s) "
        "exceeds the 60s threshold."
    )
else:
    st.success("✅ Waiting room flow is operating within normal dwell-time thresholds.")

st.markdown("---")

# --- Row 2: Telemetry Charts ---
c1, c2 = st.columns(2)

with c1:
    st.subheader("Waiting Room Occupancy Over Time (Polygonal ROI)")
    fig_occ = px.area(
        df_vis,
        x="timestamp",
        y="occupancy",
        labels={"timestamp": "Time", "occupancy": "Active Patients in Zone"},
        template="plotly_white",
        color_discrete_sequence=["#1976d2"],
    )
    st.plotly_chart(fig_occ, use_container_width=True)

with c2:
    st.subheader("Average Patient Dwell Time Trend")
    fig_wait = px.line(
        df_vis,
        x="timestamp",
        y="avg_wait_sec",
        markers=True,
        labels={"timestamp": "Time", "avg_wait_sec": "Avg Wait Time (Seconds)"},
        template="plotly_white",
        color_discrete_sequence=["#d32f2f"],
    )
    fig_wait.add_hline(y=60, line_dash="dash", line_color="orange", annotation_text="60s Alert Threshold")
    st.plotly_chart(fig_wait, use_container_width=True)

st.markdown("---")
if agg is not None and agg["hourly_distribution"]:
    st.subheader("Hourly Footfall & 14-Day P95 Dwell-Time Distribution")
    m = agg["overall_metrics"]
    a1, a2, a3 = st.columns(3)
    a1.metric("P95 Dwell Time", f"{m['p95_dwell_sec']:.1f}s")
    a2.metric("Peak Hour Window", m["peak_hour_window"])
    a3.metric("Congested Windows", len(m["congestion_peak_windows"]))

    h_col1, h_col2 = st.columns(2)
    with h_col1:
        df_hourly = pd.DataFrame(agg["hourly_distribution"])
        fig_hourly = px.bar(
            df_hourly,
            x="hour_label",
            y=["entries_count", "exits_count"],
            barmode="group",
            labels={"hour_label": "Hour Window", "value": "Footfall Count", "variable": "Direction"},
            template="plotly_white",
        )
        st.plotly_chart(fig_hourly, use_container_width=True)

    with h_col2:
        daily_rows = agg.get("daily_distribution", [])
        if daily_rows:
            df_daily = pd.DataFrame(daily_rows)
            fig_daily = px.line(
                df_daily,
                x="date",
                y=["peak_occupancy", "p95_dwell_sec"],
                markers=True,
                labels={"date": "Date", "value": "Metric Value", "variable": "Series"},
                template="plotly_white",
            )
            st.plotly_chart(fig_daily, use_container_width=True)
    st.markdown("---")

st.subheader("Raw Vision Telemetry Audit Stream")
st.dataframe(df_vis.sort_values(by="timestamp", ascending=False), width="stretch")
