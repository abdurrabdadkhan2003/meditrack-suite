import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Financial Analytics", page_icon="💰", layout="wide")

if "api" not in st.session_state or not st.session_state.api.token:
    st.warning("⚠️ Authentication required. Please log in from the main page.")
    st.stop()

api = st.session_state.api

st.title("💰 Financial & Billing Analytics")
st.markdown("Synthetic revenue performance, invoice settlement, and insurance claim adjudication metrics.")

with st.spinner("Loading financial records..."):
    invoices = api.get_invoices()
    claims = api.get_claims()

if not invoices and not claims:
    st.info("No invoice or claim records available.")
    st.stop()

df_inv = pd.DataFrame(invoices) if invoices else pd.DataFrame(
    columns=["invoice_id", "patient_id", "amount", "status", "issued_date"]
)
df_claims = pd.DataFrame(claims) if claims else pd.DataFrame(
    columns=["claim_id", "invoice_id", "claim_code", "claim_amount", "status", "submission_date"]
)

if not df_inv.empty:
    df_inv["issued_date"] = pd.to_datetime(df_inv["issued_date"], errors="coerce")
    df_inv["month_year"] = df_inv["issued_date"].dt.strftime("%Y-%m")
    df_inv["amount"] = pd.to_numeric(df_inv["amount"], errors="coerce").fillna(0.0)

# --- Row 1: Top-Level Financial KPIs ---
total_revenue = float(df_inv[df_inv["status"] == "PAID"]["amount"].sum()) if not df_inv.empty else 0.0
pending_revenue = float(df_inv[df_inv["status"] == "ISSUED"]["amount"].sum()) if not df_inv.empty else 0.0
approved_claims = int((df_claims["status"] == "APPROVED").sum()) if not df_claims.empty else 0
rejected_claims = int((df_claims["status"] == "REJECTED").sum()) if not df_claims.empty else 0
rejection_rate = (rejected_claims / len(df_claims)) * 100 if len(df_claims) > 0 else 0.0

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total Collected Revenue", f"${total_revenue:,.2f}")
col2.metric("Outstanding Invoices", f"${pending_revenue:,.2f}")
col3.metric("Approved Claims", approved_claims)
col4.metric("Claim Rejection Rate", f"{rejection_rate:.1f}%")

st.markdown("---")

# --- Row 2: Interactive Financial Charts ---
c1, c2 = st.columns(2)

with c1:
    st.subheader("Monthly Revenue by Invoice Status")
    if not df_inv.empty:
        monthly_rev = df_inv.groupby(["month_year", "status"])["amount"].sum().reset_index()
        fig_rev = px.bar(
            monthly_rev,
            x="month_year",
            y="amount",
            color="status",
            barmode="group",
            labels={"month_year": "Month", "amount": "Amount ($)", "status": "Status"},
            color_discrete_map={
                "PAID": "#2e7b32",
                "ISSUED": "#1976d2",
                "DRAFT": "#757575",
                "CANCELLED": "#d32f2f",
            },
            template="plotly_white",
        )
        st.plotly_chart(fig_rev, use_container_width=True)
    else:
        st.info("No invoice records to chart.")

with c2:
    st.subheader("Insurance Claims by Billing Procedure Code")
    if not df_claims.empty:
        code_summary = df_claims.groupby(["claim_code", "status"])["claim_amount"].sum().reset_index()
        fig_claims = px.bar(
            code_summary,
            x="claim_code",
            y="claim_amount",
            color="status",
            labels={"claim_code": "Billing Code", "claim_amount": "Claim Value ($)"},
            template="plotly_white",
        )
        st.plotly_chart(fig_claims, use_container_width=True)
    else:
        st.info("No claim records to chart.")

st.markdown("---")
st.subheader("⚖️ Claim Adjudication & Invoice Settlement (Admin RBAC)")
if api.is_admin():
    act_left, act_right = st.columns(2)
    with act_left:
        pending_claims = df_claims[df_claims["status"].isin(["PENDING", "SUBMITTED"])]
        if not pending_claims.empty:
            adj_c1, adj_c2, adj_c3 = st.columns([2, 2, 1])
            with adj_c1:
                selected_claim_id = st.selectbox(
                    "Select Pending Claim ID",
                    options=pending_claims["claim_id"].head(25).tolist(),
                )
            with adj_c2:
                target_claim_status = st.selectbox("Claim Decision", options=["APPROVED", "REJECTED"])
            with adj_c3:
                st.write("")
                if st.button("Adjudicate", width="stretch"):
                    res = api.update_claim_status(int(selected_claim_id), target_claim_status)
                    if "error" in res:
                        st.error(res["error"])
                    else:
                        st.success(f"Claim #{selected_claim_id} updated to {res.get('status', target_claim_status)}.")
                        st.rerun()
        else:
            st.info("No pending or submitted claims require adjudication.")

    with act_right:
        issued_invoices = df_inv[df_inv["status"] == "ISSUED"]
        if not issued_invoices.empty:
            inv_c1, inv_c2, inv_c3 = st.columns([2, 2, 1])
            with inv_c1:
                selected_inv_id = st.selectbox(
                    "Select Outstanding Invoice ID",
                    options=issued_invoices["invoice_id"].head(25).tolist(),
                )
            with inv_c2:
                target_inv_status = st.selectbox("Invoice Status", options=["PAID", "CANCELLED"])
            with inv_c3:
                st.write("")
                if st.button("Settle", width="stretch"):
                    res = api.update_invoice_status(int(selected_inv_id), target_inv_status)
                    if "error" in res:
                        st.error(res["error"])
                    else:
                        st.success(f"Invoice #{selected_inv_id} marked as {res.get('status', target_inv_status)}.")
                        st.rerun()
        else:
            st.info("No outstanding issued invoices.")
else:
    st.info("🔒 Claim adjudication and invoice settlement require `ADMIN` privileges.")

st.markdown("---")
st.subheader("Recent High-Value Invoices")
st.dataframe(
    df_inv.sort_values(by="amount", ascending=False).head(15),
    width="stretch",
)
