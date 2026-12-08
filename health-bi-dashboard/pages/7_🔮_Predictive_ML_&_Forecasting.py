import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from ml_forecaster import run_predictive_pipeline

st.set_page_config(page_title="Predictive ML & Forecasting", page_icon="🔮", layout="wide")

if "api" not in st.session_state or not st.session_state.api.token:
    st.warning("⚠️ Authentication required. Please log in from the main page.")
    st.stop()

api = st.session_state.api

st.title("🔮 Predictive ML & Capacity Forecasting")
st.markdown(
    "Calibrated `GradientBoostingClassifier` no-show risk scoring, `RandomForestRegressor` "
    "multi-day arrival forecasting with 95% confidence bounds, and overbooking buffer optimization."
)

horizon_days = st.radio("Forecast Horizon", options=[7, 14], horizontal=True)

with st.spinner("Running predictive ML models and syncing API forecast..."):
    live_appts = api.get_appointments()
    ml_bundle = run_predictive_pipeline(
        room_capacity=85,
        live_appointments=live_appts,
        horizon_days=horizon_days,
    )
    api_forecast = api.get_analytics_forecast(days=horizon_days)

model_metrics = ml_bundle["model_metrics"]
drift_report = ml_bundle["drift_report"]
if drift_report["training_mode"] == "LIVE_DB":
    daily_forecast = ml_bundle["daily_forecast"]
    overbooking_rows = ml_bundle["overbooking_recommendations"]
else:
    daily_forecast = api_forecast.get("daily_forecast") or ml_bundle["daily_forecast"]
    overbooking_rows = api_forecast.get("overbooking_recommendations") or ml_bundle["overbooking_recommendations"]

actuals_14d = ml_bundle["actuals_14d"]
scored_appts = ml_bundle["scored_appointments"]
feature_importances = ml_bundle["feature_importances"]

# --- Row 1: Model Evaluation KPIs ---
projected_total = sum(int(row["predicted_arrivals"]) for row in daily_forecast)
total_overbook = sum(int(row["recommended_overbook_slots"]) for row in overbooking_rows)

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("No-Show Classifier ROC-AUC", f"{model_metrics['no_show_roc_auc']:.3f}")
col2.metric("Brier Calibration Score", f"{drift_report['brier_score']:.3f}", drift_report["calibration_status"])
col3.metric("Footfall Forecaster MAE", f"{model_metrics['footfall_mae']:.2f} pts/day")
col4.metric(f"Projected {horizon_days}-Day Arrivals", f"{projected_total} Patients")
col5.metric(f"Safe {horizon_days}-Day Overbook Buffer", f"+{total_overbook} Slots")

drift_msg = (
    f"Training Source: `{drift_report['training_mode']}` | "
    f"KS Drift p-value: `{drift_report['ks_pvalue']:.3f}`"
)
if drift_report["drift_detected"]:
    st.warning(f"⚠️ Feature/Footfall Distribution Drift Detected ({drift_msg}). Retraining advised.")
else:
    st.info(f"✅ Model Calibration & Drift Nominal ({drift_msg})")

st.markdown("---")

# --- Row 2: 14-Day Actual vs Multi-Day Forecast + Feature Importances ---
c1, c2 = st.columns([3, 2])

with c1:
    st.subheader(f"14-Day Actuals vs. {horizon_days}-Day Forecast (95% CI)")
    df_act = pd.DataFrame(actuals_14d)
    df_fc = pd.DataFrame(daily_forecast)

    fig_fc = go.Figure()
    fig_fc.add_trace(
        go.Scatter(
            x=df_act["date"],
            y=df_act["actual_arrivals"],
            mode="lines+markers",
            name="14-Day Actual Arrivals",
            line=dict(color="#1976d2", width=2.5),
        )
    )
    fig_fc.add_trace(
        go.Scatter(
            x=df_fc["date"],
            y=df_fc["upper_95"],
            mode="lines",
            line=dict(width=0),
            showlegend=False,
            hoverinfo="skip",
        )
    )
    fig_fc.add_trace(
        go.Scatter(
            x=df_fc["date"],
            y=df_fc["lower_95"],
            mode="lines",
            line=dict(width=0),
            fill="tonexty",
            fillcolor="rgba(46, 123, 50, 0.18)",
            name="95% Confidence Interval",
        )
    )
    fig_fc.add_trace(
        go.Scatter(
            x=df_fc["date"],
            y=df_fc["predicted_arrivals"],
            mode="lines+markers",
            name=f"{horizon_days}-Day Forecast",
            line=dict(color="#2e7b32", width=2.5, dash="dash"),
        )
    )
    fig_fc.update_layout(
        template="plotly_white",
        xaxis_title="Date",
        yaxis_title="Daily Patient Arrivals",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    st.plotly_chart(fig_fc, use_container_width=True)

with c2:
    st.subheader("No-Show Classifier Feature Importances")
    df_fi = pd.DataFrame(
        [{"feature": k, "importance": v} for k, v in feature_importances.items()]
    ).sort_values("importance", ascending=True)
    fig_fi = px.bar(
        df_fi,
        x="importance",
        y="feature",
        orientation="h",
        labels={"importance": "Normalized Weight", "feature": "Feature"},
        template="plotly_white",
        color_discrete_sequence=["#ed6c02"],
    )
    st.plotly_chart(fig_fi, use_container_width=True)

st.markdown("---")

# --- Row 3: Overbooking Buffer Schedule ---
st.subheader(f"📅 {horizon_days}-Day Overbooking & Clinician Staffing Recommendations")
df_overbook = pd.DataFrame(overbooking_rows)
df_fc_staff = pd.DataFrame(daily_forecast)[["date", "peak_hour_window", "required_clinicians"]]
df_merged_plan = df_overbook.merge(df_fc_staff, on="date", how="left")
st.dataframe(df_merged_plan, width="stretch")

st.markdown("---")

# --- Row 4: Interactive High-Risk No-Show Intervention Queue ---
st.subheader("🎯 High-Risk No-Show Intervention Queue")
df_scored = pd.DataFrame(scored_appts).sort_values("no_show_probability", ascending=False)

f_col1, f_col2 = st.columns(2)
with f_col1:
    selected_tiers = st.multiselect(
        "Filter by Risk Tier",
        options=["HIGH", "MEDIUM", "LOW"],
        default=["HIGH", "MEDIUM"],
    )
with f_col2:
    dept_options = sorted(df_scored["department"].unique().tolist())
    selected_depts = st.multiselect(
        "Filter by Department",
        options=dept_options,
        default=dept_options,
    )

filtered_queue = df_scored[
    (df_scored["risk_tier"].isin(selected_tiers))
    & (df_scored["department"].isin(selected_depts))
]
st.dataframe(filtered_queue, width="stretch")

csv_queue = filtered_queue.to_csv(index=False).encode("utf-8")
st.download_button(
    label="⬇️ Export Intervention Queue (CSV)",
    data=csv_queue,
    file_name="meditrack_noshow_intervention_queue.csv",
    mime="text/csv",
    on_click=lambda: api.log_audit_event("EXPORT_INTERVENTION_CSV", "Exported ML no-show intervention queue"),
    width="stretch",
)

st.markdown("---")
st.subheader("🛠️ Trigger Outreach / Overbooking Action")
queue_ids = filtered_queue["appointment_id"].dropna().astype(int).tolist()
fallback_ids = [int(a["appointment_id"]) for a in live_appts[:30]] if live_appts else [5001]
appt_choices = queue_ids[:30] if queue_ids else fallback_ids

act_c1, act_c2, act_c3 = st.columns([2, 2, 1])
with act_c1:
    target_appt_id = st.selectbox("Target Appointment ID", options=appt_choices)
with act_c2:
    target_status = st.selectbox("Action / New Status", options=["SCHEDULED", "COMPLETED", "CANCELLED", "NO_SHOW"])
with act_c3:
    st.write("")
    if st.button("Execute Action", width="stretch"):
        res = api.update_appointment_status(int(target_appt_id), target_status)
        if "error" in res:
            st.error(res["error"])
        else:
            st.success(f"Appointment #{target_appt_id} synced as {res.get('status', target_status)}.")
            st.rerun()
