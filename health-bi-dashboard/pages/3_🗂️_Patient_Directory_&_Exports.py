from datetime import date

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Patient Directory & Exports", page_icon="🗂️", layout="wide")

if "api" not in st.session_state or not st.session_state.api.token:
    st.warning("⚠️ Authentication required. Please log in from the main page.")
    st.stop()

api = st.session_state.api

st.title("🗂️ Patient Directory & Audit Exports")
st.markdown("Searchable patient records, new patient intake, and one-click CSV compliance exports.")

with st.expander("➕ Register New Patient"):
    with st.form("register_patient_form"):
        p_c1, p_c2, p_c3, p_c4 = st.columns(4)
        first_name = p_c1.text_input("First Name")
        last_name = p_c2.text_input("Last Name")
        dob = p_c3.date_input("Date of Birth", value=date(1992, 6, 15))
        contact = p_c4.text_input("Contact Number", placeholder="+91-9800000000")
        create_submitted = st.form_submit_button("Register Patient")
        if create_submitted:
            if not first_name.strip() or not last_name.strip():
                st.error("First name and last name are required.")
            else:
                res = api.create_patient(
                    first_name=first_name.strip(),
                    last_name=last_name.strip(),
                    date_of_birth=dob.isoformat(),
                    contact_number=contact.strip() or None,
                )
                if "error" in res:
                    st.error(res["error"])
                else:
                    st.success(f"Registered patient #{res['patient_id']} ({first_name} {last_name}).")
                    st.rerun()

with st.spinner("Fetching directory..."):
    patients = api.get_patients()
    appointments = api.get_appointments()
    invoices = api.get_invoices()

df_patients = pd.DataFrame(patients)
df_appts = pd.DataFrame(appointments)
df_inv = pd.DataFrame(invoices)

if df_patients.empty:
    st.info("No patient records found.")
    st.stop()

# --- Search & Filter Bar ---
search_query = st.text_input("🔍 Search Patient by First Name, Last Name, or Contact Number", "")

if search_query:
    mask = (
        df_patients["first_name"].astype(str).str.contains(search_query, case=False, na=False)
        | df_patients["last_name"].astype(str).str.contains(search_query, case=False, na=False)
        | df_patients["contact_number"].astype(str).str.contains(search_query, case=False, na=False)
    )
    filtered_patients = df_patients[mask]
else:
    filtered_patients = df_patients

st.write(f"Showing **{len(filtered_patients)}** of **{len(df_patients)}** synthetic patient records.")
st.dataframe(filtered_patients, width="stretch")

st.markdown("---")
st.subheader("📥 Compliance & Audit CSV Exports")

if api.is_admin():
    exp_col1, exp_col2, exp_col3 = st.columns(3)

    with exp_col1:
        csv_patients = filtered_patients.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="⬇️ Download Patient Directory (CSV)",
            data=csv_patients,
            file_name="meditrack_patients_export.csv",
            mime="text/csv",
            on_click=lambda: api.log_audit_event("EXPORT_PATIENT_CSV", "Downloaded compliance patient directory CSV"),
            width="stretch",
        )

    with exp_col2:
        csv_appts = df_appts.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="⬇️ Download Appointments Log (CSV)",
            data=csv_appts,
            file_name="meditrack_appointments_export.csv",
            mime="text/csv",
            on_click=lambda: api.log_audit_event("EXPORT_APPT_CSV", "Downloaded appointments audit CSV"),
            width="stretch",
        )

    with exp_col3:
        csv_inv = df_inv.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="⬇️ Download Billing Ledger (CSV)",
            data=csv_inv,
            file_name="meditrack_billing_export.csv",
            mime="text/csv",
            on_click=lambda: api.log_audit_event("EXPORT_BILLING_CSV", "Downloaded billing ledger CSV"),
            width="stretch",
        )
else:
    st.info("🔒 Bulk compliance CSV exports are restricted to `ADMIN` role accounts.")
