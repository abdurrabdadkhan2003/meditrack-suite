import streamlit as st
from api_client import APP_VERSION, MeditrackAPIClient

st.set_page_config(page_title="Meditrack BI | Login", page_icon="🏥", layout="centered")

if "api" not in st.session_state:
    st.session_state.api = MeditrackAPIClient()

api = st.session_state.api

st.title("🏥 Checklife Health Care Services")
st.subheader(f"Business Intelligence & AI Operations Portal ({APP_VERSION})")
st.markdown("---")

if not api.token:
    st.info("System locked. Sign in with your Checklife clinical operations credentials.")
    with st.form("login_form"):
        username = st.text_input("Username", placeholder="e.g. admin_user, staff_user, clinician_user")
        password = st.text_input("Password", type="password", placeholder="Enter password")
        submitted = st.form_submit_button("Authenticate")

        if submitted:
            if api.login(username.strip(), password):
                st.success("Authentication successful. Navigation unlocked.")
                st.rerun()
            else:
                st.error("Invalid credentials. Access denied.")

    with st.expander("Synthetic Development Credentials"):
        st.code(
            "Admin:     admin_user / admin123\n"
            "Staff:     staff_user / staff123\n"
            "Clinician: clinician_user / clinician123",
            language="text",
        )
else:
    role_label = (getattr(api, "role", "admin") or "admin").upper()
    user_label = getattr(api, "username", None) or "admin_user"
    st.success(f"✅ Secure connection established as **{user_label}** (`{role_label}`).")
    health = api.get_system_health()
    c1, c2, c3 = st.columns(3)
    c1.metric("API Connectivity", health["api_status"])
    c2.metric("Database Engine", health["db_status"])
    c3.metric("Release Version", health["version"])
    st.write("Use the sidebar to navigate across the 9 operational, financial, vision, and AI portals.")

    if st.button("Terminate Session"):
        api.logout()
        st.rerun()
