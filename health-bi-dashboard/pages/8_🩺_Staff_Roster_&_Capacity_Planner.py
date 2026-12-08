import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from ml_forecaster import simulate_surge_capacity

st.set_page_config(page_title="Staff Roster & Capacity Planner", page_icon="🩺", layout="wide")

if "api" not in st.session_state or not st.session_state.api.token:
    st.warning("⚠️ Authentication required. Please log in from the main page.")
    st.stop()

api = st.session_state.api

st.title("🩺 Staff Roster & Capacity Planner")
st.markdown(
    "Department shift coverage heatmap, clinician utilization gauges, and an interactive "
    "What-If Surge & Shift Simulator (1:18 clinician-to-patient SLA)."
)

with st.spinner("Loading clinician shift roster..."):
    roster_payload = api.get_staff_roster()
    forecast_payload = api.get_analytics_forecast(days=7)

roster = roster_payload.get("roster", [])
if not roster:
    st.info("No clinician roster records available.")
    st.stop()

df_roster = pd.DataFrame(roster)

# --- Row 1: Top-Level Staffing KPIs ---
col1, col2, col3, col4 = st.columns(4)
col1.metric("Total Rostered Clinicians", roster_payload.get("total_staff", len(df_roster)))
col2.metric("Currently On-Duty", roster_payload.get("on_duty_count", 0))
col3.metric("Mean Shift Utilization", f"{roster_payload.get('avg_utilization_rate', 0.0):.1f}%")
col4.metric("Active Departments", len(roster_payload.get("department_summary", {})))

st.markdown("---")

# --- Row 2: Department Shift Coverage Heatmap & Utilization Gauges ---
c1, c2 = st.columns(2)

with c1:
    st.subheader("Department Shift Coverage Heatmap")
    departments = ["General OPD", "Dental", "Diagnostics", "Pharmacy"]
    shifts = ["Morning", "Afternoon", "Evening"]
    active_df = df_roster[df_roster["shift_status"].isin(["ON_DUTY", "ON_CALL"])]
    pivot = (
        active_df.groupby(["department", "shift"])
        .size()
        .unstack(fill_value=0)
        .reindex(index=departments, columns=shifts, fill_value=0)
    )
    fig_heat = px.imshow(
        pivot,
        text_auto=True,
        color_continuous_scale="Blues",
        labels=dict(x="Shift Window", y="Department", color="Active Staff"),
        aspect="auto",
    )
    st.plotly_chart(fig_heat, use_container_width=True)

with c2:
    st.subheader("Department Utilization Gauges")
    dept_util = df_roster.groupby("department")["utilization_rate"].mean().to_dict()
    g_cols = st.columns(2)
    for idx, dept in enumerate(departments):
        val = round(float(dept_util.get(dept, 0.0)), 1)
        fig_gauge = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=val,
                title={"text": dept, "font": {"size": 14}},
                number={"suffix": "%"},
                gauge={
                    "axis": {"range": [0, 100]},
                    "bar": {"color": "#d32f2f" if val >= 85 else "#1976d2"},
                    "steps": [
                        {"range": [0, 70], "color": "#e8f5e9"},
                        {"range": [70, 85], "color": "#fff3e0"},
                        {"range": [85, 100], "color": "#ffebee"},
                    ],
                },
            )
        )
        fig_gauge.update_layout(height=210, margin=dict(l=20, r=20, t=40, b=10))
        g_cols[idx % 2].plotly_chart(fig_gauge, use_container_width=True)

st.markdown("---")

# --- Row 3: Interactive What-If Surge & Shift Simulator ---
st.subheader("⚡ What-If Surge & Shift Simulator")
fc_days = forecast_payload.get("daily_forecast", [])
forecast_avg_load = (
    int(round(sum(int(d["predicted_arrivals"]) for d in fc_days) / len(fc_days)))
    if fc_days
    else 95
)
baseline_demand = max(72, forecast_avg_load)

sim_c1, sim_c2 = st.columns(2)
with sim_c1:
    surge_pct = st.slider(
        "Simulated Patient Volume Surge (%)",
        min_value=10,
        max_value=50,
        value=20,
        step=5,
    )
with sim_c2:
    absent_count = st.slider(
        "Unexpected Absent Clinicians",
        min_value=0,
        max_value=6,
        value=1,
        step=1,
    )

sim_result = simulate_surge_capacity(
    roster=roster,
    surge_pct=surge_pct,
    absent_clinicians=absent_count,
    baseline_daily_patients=baseline_demand,
    patients_per_clinician=18,
)

s1, s2, s3, s4 = st.columns(4)
s1.metric("Projected Patient Load", f"{sim_result['projected_patient_demand']} pts", f"Base: {baseline_demand}")
s2.metric("Available Clinicians", sim_result["available_clinicians"])
s3.metric("Required Clinicians (1:18)", sim_result["required_clinicians"])
s4.metric("Net Staffing Balance", f"{sim_result['staffing_gap']:+d}")

if sim_result["alert_level"] == "CRITICAL":
    st.error(
        f"🚨 CRITICAL STAFFING DEFICIT: Short by {abs(sim_result['staffing_gap'])} clinicians "
        f"under +{surge_pct}% surge with {absent_count} absences. Dispatch ON-CALL staff immediately."
    )
elif sim_result["alert_level"] == "WARNING":
    st.warning(
        f"⚠️ STAFFING GAP WARNING: Short by {abs(sim_result['staffing_gap'])} clinician. "
        "Activate cross-department float coverage."
    )
else:
    st.success(
        f"✅ CAPACITY NOMINAL: Staffing surplus of +{sim_result['staffing_gap']} clinicians "
        f"satisfies +{surge_pct}% surge load."
    )

st.markdown("---")
st.subheader("🛠️ Shift Roster Assignment (Admin RBAC)")
if api.is_admin():
    ed_c1, ed_c2, ed_c3, ed_c4 = st.columns([2, 1, 1, 1])
    staff_map = {f"#{m['staff_id']} {m['name']} ({m['department']})": m["staff_id"] for m in roster}
    selected_label = ed_c1.selectbox("Clinician", options=list(staff_map.keys()))
    new_shift = ed_c2.selectbox("Shift Window", options=["Morning", "Afternoon", "Evening"])
    new_status = ed_c3.selectbox("Duty Status", options=["ON_DUTY", "ON_CALL", "OFF_SHIFT"])
    ed_c4.write("")
    if ed_c4.button("Update Shift", width="stretch"):
        res = api.update_staff_member(
            staff_id=int(staff_map[selected_label]),
            shift=new_shift,
            shift_status=new_status,
        )
        if "error" in res:
            st.error(res["error"])
        else:
            st.success("Clinician shift assignment updated.")
            st.rerun()
else:
    st.info("🔒 Shift roster edits require `ADMIN` privileges.")

st.markdown("---")
st.subheader("📋 Full Clinician Shift Roster")
st.dataframe(df_roster, width="stretch")
