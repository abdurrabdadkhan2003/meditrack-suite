from datetime import timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Operational Analytics", page_icon="📊", layout="wide")

if "api" not in st.session_state or not st.session_state.api.token:
    st.warning("⚠️ Authentication required. Please log in from the main page.")
    st.stop()

api = st.session_state.api

st.title("📊 Operational Analytics & Footfall")
st.markdown("Real-time clinic utilization metrics directly from the Meditrack database.")

with st.spinner("Compiling operational data..."):
    patients = api.get_patients()
    appointments = api.get_appointments()

if not appointments:
    st.info("No appointment data available for visualization.")
    st.stop()

df_appts = pd.DataFrame(appointments)
df_appts["scheduled_time"] = pd.to_datetime(df_appts["scheduled_time"], errors="coerce")
df_appts = df_appts.dropna(subset=["scheduled_time"])
df_appts["date_only"] = df_appts["scheduled_time"].dt.date
if "department" not in df_appts.columns:
    df_appts["department"] = "General OPD"

# --- Filters ---
f1, f2 = st.columns(2)
with f1:
    window_choice = st.selectbox(
        "Time Window",
        options=["Last 14 Days", "Last 7 Days", "Last 30 Days", "All Records"],
        index=0,
    )
with f2:
    depts = sorted(df_appts["department"].dropna().unique().tolist())
    selected_depts = st.multiselect("Departments", options=depts, default=depts)

max_hist_date = pd.Timestamp.now().date()
window_days_map = {"Last 7 Days": 7, "Last 14 Days": 14, "Last 30 Days": 30}
if window_choice in window_days_map:
    cutoff = max_hist_date - timedelta(days=window_days_map[window_choice] - 1)
    df_filtered = df_appts[
        (df_appts["date_only"] >= cutoff)
        & (df_appts["date_only"] <= max_hist_date)
        & (df_appts["department"].isin(selected_depts))
    ]
else:
    df_filtered = df_appts[df_appts["department"].isin(selected_depts)]

if df_filtered.empty:
    st.info("No appointments match the selected time window and department filters.")
    st.stop()

# --- Row 1: KPI Metrics ---
total_appts = len(df_filtered)
completed = int((df_filtered["status"] == "COMPLETED").sum())
no_shows = int((df_filtered["status"] == "NO_SHOW").sum())
completion_rate = (completed / total_appts) * 100 if total_appts > 0 else 0.0

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("Registered Patients", len(patients))
col2.metric("Filtered Bookings", total_appts)
col3.metric("Completed Consults", completed)
col4.metric("No-Shows", no_shows)
col5.metric("Completion Rate", f"{completion_rate:.1f}%")

st.markdown("---")

# --- Row 2: Charts ---
chart_col1, chart_col2 = st.columns(2)

with chart_col1:
    st.subheader(f"Daily Appointment Volume ({window_choice})")
    daily_counts = df_filtered.groupby("date_only").size().reset_index(name="count")
    daily_counts = daily_counts.sort_values("date_only")
    fig_line = px.line(
        daily_counts,
        x="date_only",
        y="count",
        markers=True,
        labels={"date_only": "Date", "count": "Appointments"},
        template="plotly_white",
    )
    st.plotly_chart(fig_line, use_container_width=True)

with chart_col2:
    st.subheader("Appointment Status Distribution")
    status_counts = df_filtered["status"].value_counts().reset_index()
    status_counts.columns = ["status", "count"]
    fig_pie = px.pie(
        status_counts,
        names="status",
        values="count",
        hole=0.4,
        color="status",
        color_discrete_map={
            "COMPLETED": "#2e7b32",
            "SCHEDULED": "#1976d2",
            "NO_SHOW": "#d32f2f",
            "CANCELLED": "#ed6c02",
        },
    )
    st.plotly_chart(fig_pie, use_container_width=True)
