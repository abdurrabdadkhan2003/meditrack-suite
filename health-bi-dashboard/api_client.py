from datetime import datetime, timedelta
import os
import random
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
import requests

load_dotenv()

APP_VERSION = os.getenv("APP_VERSION", "v3.2-release")


class MeditrackAPIClient:
    def __init__(self):
        self.base_url = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
        self.token: Optional[str] = None
        self.username: Optional[str] = None
        self.role: str = "staff"
        self._claim_overrides: Dict[int, str] = {}
        self._invoice_overrides: Dict[int, str] = {}
        self._appt_overrides: Dict[int, str] = {}
        self._staff_overrides: Dict[int, Dict[str, Any]] = {}
        self._extra_patients: List[dict] = []
        self._local_audit_events: List[dict] = []
        self._local_toggles: Dict[str, Any] = {
            "auto_overbook": True,
            "sms_escalation": True,
            "float_dispatch": False,
            "updated_by": "system",
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    def login(self, username: str, password: str) -> bool:
        try:
            response = requests.post(
                f"{self.base_url}/login",
                data={"username": username, "password": password},
                timeout=3,
            )
            if response.status_code == 200:
                payload = response.json()
                self.token = payload.get("access_token")
                self.username = payload.get("username", username)
                self.role = payload.get("role", "admin" if username == "admin_user" else "staff")
                return True
            return False
        except requests.exceptions.RequestException:
            offline_users = {
                "admin_user": ("admin123", "admin"),
                "staff_user": ("staff123", "staff"),
                "clinician_user": ("clinician123", "clinician"),
            }
            if username in offline_users and password == offline_users[username][0]:
                self.token = "offline_synthetic_dev_token"
                self.username = username
                self.role = offline_users[username][1]
                return True
        return False

    def logout(self) -> None:
        self.token = None
        self.username = None
        self.role = "staff"

    def is_admin(self) -> bool:
        return (self.role or "").lower() == "admin"

    def _get_headers(self) -> Dict[str, str]:
        if not self.token:
            return {}
        return {"Authorization": f"Bearer {self.token}"}

    def _get_paginated(self, path: str, extra_params: Optional[dict] = None, page_size: int = 1000) -> Optional[List[dict]]:
        """Fetches full collection from a paginated FastAPI endpoint, returning None when offline."""
        records: List[dict] = []
        skip = 0
        try:
            while True:
                params: Dict[str, Any] = {"skip": skip, "limit": page_size}
                if extra_params:
                    params.update(extra_params)
                resp = requests.get(
                    f"{self.base_url}{path}",
                    headers=self._get_headers(),
                    params=params,
                    timeout=3,
                )
                if resp.status_code != 200:
                    return None
                batch = resp.json()
                records.extend(batch)
                if len(batch) < page_size:
                    return records
                skip += page_size
        except requests.exceptions.RequestException:
            return None

    def get_patients(self) -> List[dict]:
        live = self._get_paginated("/patients")
        if live is not None:
            return live
        return self._generate_fallback_patients() + list(self._extra_patients)

    def create_patient(
        self,
        first_name: str,
        last_name: str,
        date_of_birth: str,
        contact_number: Optional[str] = None,
    ) -> dict:
        payload = {
            "first_name": first_name,
            "last_name": last_name,
            "date_of_birth": date_of_birth,
            "contact_number": contact_number,
        }
        try:
            resp = requests.post(
                f"{self.base_url}/patients",
                headers=self._get_headers(),
                json=payload,
                timeout=3,
            )
            if resp.status_code == 201:
                return resp.json()
            return {"error": resp.json().get("detail", "Validation failed"), "status_code": resp.status_code}
        except requests.exceptions.RequestException:
            new_id = 201 + len(self._extra_patients)
            record = {
                "patient_id": new_id,
                **payload,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            self._extra_patients.append(record)
            self.log_audit_event("CREATE_PATIENT", f"Registered patient #{new_id} ({first_name} {last_name})")
            return record

    def get_appointments(self) -> List[dict]:
        live = self._get_paginated("/appointments")
        if live is not None:
            return live
        appts = self._generate_fallback_appointments()
        for row in appts:
            if row["appointment_id"] in self._appt_overrides:
                row["status"] = self._appt_overrides[row["appointment_id"]]
        return appts

    def get_visits(self, reason_for_visit: Optional[str] = None) -> List[dict]:
        extra = {"reason_for_visit": reason_for_visit} if reason_for_visit else None
        live = self._get_paginated("/visits", extra_params=extra)
        return live if live is not None else []

    def get_invoices(self) -> List[dict]:
        live = self._get_paginated("/invoices")
        if live is not None:
            return live

        rng = random.Random(42)
        statuses = ["PAID", "PAID", "PAID", "ISSUED", "CANCELLED"]
        invoices = []
        base_date = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
        for i in range(1, 421):
            dt = base_date - timedelta(days=rng.randint(0, 75))
            st = self._invoice_overrides.get(i, rng.choice(statuses))
            invoices.append(
                {
                    "invoice_id": i,
                    "patient_id": rng.randint(1, 200),
                    "appointment_id": rng.randint(1, 450),
                    "amount": round(rng.uniform(50.0, 750.0), 2),
                    "status": st,
                    "issued_date": dt.strftime("%Y-%m-%d %H:%M:%S"),
                }
            )
        return invoices

    def get_claims(self) -> List[dict]:
        live = self._get_paginated("/claims")
        if live is not None:
            return live

        rng = random.Random(101)
        statuses = ["APPROVED"] * 6 + ["PENDING"] * 2 + ["SUBMITTED", "REJECTED"]
        codes = ["CONSULT-001", "LAB-DENTAL-02", "DIAG-PANEL-04", "PROC-BASIC-11"]
        claims = []
        base_date = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
        for c_id in range(1, 261):
            dt = base_date - timedelta(days=rng.randint(0, 75))
            claims.append(
                {
                    "claim_id": c_id,
                    "invoice_id": rng.randint(1, 420),
                    "claim_code": rng.choice(codes),
                    "claim_amount": round(rng.uniform(40.0, 500.0), 2),
                    "status": self._claim_overrides.get(c_id, rng.choice(statuses)),
                    "submission_date": dt.strftime("%Y-%m-%d %H:%M:%S"),
                }
            )
        return claims

    def _generate_fallback_patients(self) -> List[dict]:
        rng = random.Random(42)
        first_names = ["Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Riya", "Aadhya", "Ananya", "Diya"]
        last_names = ["Sharma", "Verma", "Patel", "Reddy", "Nair", "Iyer", "Khan", "Rao", "Das", "Joshi"]
        base_dt = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)
        patients = []
        for i in range(1, 201):
            patients.append(
                {
                    "patient_id": i,
                    "first_name": rng.choice(first_names),
                    "last_name": rng.choice(last_names),
                    "date_of_birth": f"{rng.randint(1960, 2005)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
                    "contact_number": f"+91-98{10000000 + i:08d}",
                    "created_at": (base_dt - timedelta(days=rng.randint(1, 180))).strftime("%Y-%m-%d %H:%M:%S"),
                }
            )
        return patients

    def _generate_fallback_appointments(self) -> List[dict]:
        rng = random.Random(42)
        depts = ["General OPD", "Dental", "Diagnostics", "Pharmacy"]
        statuses = ["COMPLETED"] * 7 + ["NO_SHOW", "CANCELLED"]
        base_dt = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)
        appts = []
        for i in range(1, 521):
            is_upcoming = i > 400
            day_off = rng.randint(1, 14) if is_upcoming else -rng.randint(0, 60)
            hour = rng.randint(8, 17)
            dt = (base_dt + timedelta(days=day_off)).replace(hour=hour, minute=rng.choice([0, 15, 30, 45]))
            appts.append(
                {
                    "appointment_id": i,
                    "patient_id": rng.randint(1, 200),
                    "staff_id": rng.randint(1, 12),
                    "scheduled_time": dt.strftime("%Y-%m-%d %H:%M:%S"),
                    "status": "SCHEDULED" if is_upcoming else rng.choice(statuses),
                    "department": rng.choice(depts),
                    "lead_time_days": rng.randint(1, 40),
                    "prior_no_show_count": rng.choice([0, 0, 1, 1, 2, 3, 4]),
                    "sms_reminder_sent": rng.random() < 0.68,
                }
            )
        return appts

    def get_vision_telemetry(self) -> List[dict]:
        """Fetches and parses YOLOv8 waiting room telemetry from the Visits endpoint."""
        vision_logs = self.get_visits(reason_for_visit="VISION_AUTO_TELEMETRY")

        parsed_data = []
        for v in vision_logs:
            try:
                notes = v.get("notes", "")
                parts = {p.split(":")[0].strip(): p.split(":")[1].strip() for p in notes.split("|")}
                parsed_data.append(
                    {
                        "timestamp": v.get("visit_date"),
                        "entries": int(parts.get("Entries", 0)),
                        "exits": int(parts.get("Exits", 0)),
                        "occupancy": int(parts.get("Occ", 0)),
                        "avg_wait_sec": float(parts.get("AvgWait", "0").replace("s", "")),
                    }
                )
            except Exception:
                continue

        if parsed_data:
            return parsed_data

        # Synthetic 14-day multi-hour fallback when offline
        rng = random.Random(77)
        today = datetime.now().replace(hour=8, minute=0, second=0, microsecond=0)
        fallback_logs = []
        for day_offset in range(13, -1, -1):
            day_base = today - timedelta(days=day_offset)
            entries, exits = 0, 0
            for step in range(10):
                t = day_base + timedelta(hours=step)
                is_peak = step in (2, 3, 4, 7, 8)
                entries += rng.randint(4, 9) if is_peak else rng.randint(2, 5)
                exits = min(entries, exits + rng.randint(2, 7))
                occ = max(1, min(18, (entries - exits) % 15 + (4 if is_peak else 1)))
                wait_s = round(rng.uniform(36.0, 56.0) if is_peak else rng.uniform(18.0, 38.0), 1)
                fallback_logs.append(
                    {
                        "timestamp": t.strftime("%Y-%m-%d %H:%M:%S"),
                        "entries": entries,
                        "exits": exits,
                        "occupancy": occ,
                        "avg_wait_sec": wait_s,
                    }
                )
        return fallback_logs

    def get_system_health(self) -> dict:
        deep = self.get_deep_health()
        return {
            "api_status": "ONLINE" if deep.get("status") == "ONLINE" else "STANDALONE_MODE",
            "db_status": deep.get("db_status", "SYNTHETIC_REPLICA_ACTIVE"),
            "vision_node": "STREAMING (YOLOv8n MPS)" if deep.get("status") == "ONLINE" else "BUFFERED_TELEMETRY",
            "latency_ms": deep.get("api_latency_ms", deep.get("db_latency_ms", 15.0)),
            "uptime_pct": 99.98 if deep.get("status") == "ONLINE" else 99.95,
            "version": deep.get("version", APP_VERSION),
        }

    def get_deep_health(self) -> dict:
        start_time = datetime.now()
        try:
            response = requests.get(
                f"{self.base_url}/health/deep",
                headers=self._get_headers(),
                timeout=2,
            )
            api_latency_ms = round((datetime.now() - start_time).total_seconds() * 1000, 2)
            if response.status_code == 200:
                payload = response.json()
                payload["api_latency_ms"] = api_latency_ms
                return payload
        except requests.exceptions.RequestException:
            pass

        rng = random.Random(int(datetime.now().timestamp()) // 60)
        synth_latency = round(rng.uniform(11.4, 24.8), 2)
        return {
            "status": "STANDALONE_MODE",
            "service": "clinic-ops-api",
            "version": APP_VERSION,
            "db_status": "SYNTHETIC_REPLICA_ACTIVE",
            "db_latency_ms": round(synth_latency * 0.45, 2),
            "api_latency_ms": synth_latency,
            "active_services": {
                "auth_jwt": "STANDALONE",
                "billing_engine": "SYNTHETIC_ACTIVE",
                "ml_forecast_bridge": "ACTIVE",
                "vision_telemetry_ingest": "BUFFERED",
            },
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    def get_staff_roster(
        self,
        department: Optional[str] = None,
        shift_status: Optional[str] = None,
    ) -> dict:
        params: Dict[str, Any] = {}
        if department:
            params["department"] = department
        if shift_status:
            params["shift_status"] = shift_status
        try:
            response = requests.get(
                f"{self.base_url}/staff/roster",
                headers=self._get_headers(),
                params=params,
                timeout=2,
            )
            if response.status_code == 200:
                return response.json()
        except requests.exceptions.RequestException:
            pass

        payload = self._generate_fallback_staff_roster(department=department, shift_status=shift_status)
        if self._staff_overrides:
            for member in payload["roster"]:
                if member["staff_id"] in self._staff_overrides:
                    member.update(self._staff_overrides[member["staff_id"]])
                    cap = max(1, int(member["max_capacity"]))
                    member["utilization_rate"] = round(min(100.0, (member["assigned_patients"] / cap) * 100.0), 1)
            on_duty = [m for m in payload["roster"] if m["shift_status"] == "ON_DUTY"]
            payload["on_duty_count"] = len(on_duty)
            payload["avg_utilization_rate"] = (
                round(sum(m["utilization_rate"] for m in on_duty) / len(on_duty), 1) if on_duty else 0.0
            )
        return payload

    def update_staff_member(
        self,
        staff_id: int,
        shift: Optional[str] = None,
        shift_status: Optional[str] = None,
        max_capacity: Optional[int] = None,
    ) -> dict:
        if not self.is_admin():
            return {"error": "Admin privileges required", "status": "FORBIDDEN"}
        body: Dict[str, Any] = {}
        if shift:
            body["shift"] = shift
        if shift_status:
            body["shift_status"] = shift_status
        if max_capacity is not None:
            body["max_capacity"] = int(max_capacity)
        try:
            resp = requests.patch(
                f"{self.base_url}/staff/{staff_id}",
                headers=self._get_headers(),
                json=body,
                timeout=3,
            )
            if resp.status_code == 200:
                return resp.json()
            return {"error": resp.json().get("detail", "Update failed"), "status": "ERROR"}
        except requests.exceptions.RequestException:
            self._staff_overrides[int(staff_id)] = body
            self.log_audit_event("UPDATE_STAFF_ROSTER", f"Updated clinician #{staff_id} ({body})")
            return {"staff_id": int(staff_id), **body, "mode": "STANDALONE_FALLBACK"}

    @staticmethod
    def _generate_fallback_staff_roster(
        department: Optional[str] = None,
        shift_status: Optional[str] = None,
    ) -> dict:
        staff_specs = [
            (1, "Dr. Ayesha Rahman", "Senior Physician", "General OPD", "Morning", "ON_DUTY", 16, 18),
            (2, "Dr. Vikram Rao", "General Practitioner", "General OPD", "Morning", "ON_DUTY", 15, 18),
            (3, "Dr. Meera Nair", "General Practitioner", "General OPD", "Afternoon", "ON_DUTY", 14, 18),
            (4, "Dr. Arjun Joshi", "Attending Physician", "General OPD", "Evening", "ON_CALL", 6, 18),
            (5, "Dr. Sana Khan", "Chief Dental Surgeon", "Dental", "Morning", "ON_DUTY", 13, 15),
            (6, "Dr. Rohan Verma", "Orthodontist", "Dental", "Afternoon", "ON_DUTY", 11, 15),
            (7, "Dr. Priya Iyer", "Dental Hygienist", "Dental", "Evening", "OFF_SHIFT", 0, 12),
            (8, "Dr. Kabir Patel", "Diagnostic Pathologist", "Diagnostics", "Morning", "ON_DUTY", 17, 20),
            (9, "Dr. Diya Das", "Radiologist", "Diagnostics", "Afternoon", "ON_DUTY", 15, 20),
            (10, "Dr. Vivaan Sharma", "Lab Specialist", "Diagnostics", "Evening", "ON_CALL", 8, 18),
            (11, "Dr. Ananya Reddy", "Lead Clinical Pharmacist", "Pharmacy", "Morning", "ON_DUTY", 19, 24),
            (12, "Dr. Aditya Menon", "Dispensing Pharmacist", "Pharmacy", "Afternoon", "ON_DUTY", 16, 24),
        ]
        roster = []
        for sid, name, role, dept, shift, status_val, assigned, cap in staff_specs:
            util = round((assigned / cap) * 100.0, 1) if cap > 0 else 0.0
            roster.append(
                {
                    "staff_id": sid,
                    "name": name,
                    "role": role,
                    "department": dept,
                    "shift": shift,
                    "shift_status": status_val,
                    "assigned_patients": assigned,
                    "max_capacity": cap,
                    "utilization_rate": util,
                }
            )
        if department:
            roster = [m for m in roster if m["department"].lower() == department.lower()]
        if shift_status:
            roster = [m for m in roster if m["shift_status"].upper() == shift_status.upper()]

        on_duty = [m for m in roster if m["shift_status"] == "ON_DUTY"]
        avg_util = round(sum(m["utilization_rate"] for m in on_duty) / len(on_duty), 1) if on_duty else 0.0
        dept_summary: Dict[str, int] = {}
        for member in roster:
            dept_summary[member["department"]] = dept_summary.get(member["department"], 0) + 1

        return {
            "total_staff": len(roster),
            "on_duty_count": len(on_duty),
            "avg_utilization_rate": avg_util,
            "department_summary": dept_summary,
            "roster": roster,
        }

    def get_analytics_forecast(self, days: int = 7) -> dict:
        """Fetches 7-to-14-day forecast, no-show summary, and overbooking buffers from API or ML fallback."""
        try:
            response = requests.get(
                f"{self.base_url}/analytics/forecast",
                headers=self._get_headers(),
                params={"days": days},
                timeout=3,
            )
            if response.status_code == 200:
                return response.json()
        except requests.exceptions.RequestException:
            pass

        from ml_forecaster import run_predictive_pipeline

        pipeline_out = run_predictive_pipeline(horizon_days=days)
        pipeline_out["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        pipeline_out["model_version"] = APP_VERSION
        return pipeline_out

    def get_analytics_summary(self) -> Optional[dict]:
        try:
            resp = requests.get(
                f"{self.base_url}/analytics/summary",
                headers=self._get_headers(),
                timeout=2,
            )
            if resp.status_code == 200:
                return resp.json()
        except requests.exceptions.RequestException:
            pass
        return None

    def get_operational_toggles(self) -> dict:
        try:
            resp = requests.get(
                f"{self.base_url}/operations/toggles",
                headers=self._get_headers(),
                timeout=2,
            )
            if resp.status_code == 200:
                return resp.json()
        except requests.exceptions.RequestException:
            pass
        return dict(self._local_toggles)

    def update_operational_toggles(self, toggles: Dict[str, bool]) -> dict:
        try:
            resp = requests.put(
                f"{self.base_url}/operations/toggles",
                headers=self._get_headers(),
                json=toggles,
                timeout=2,
            )
            if resp.status_code == 200:
                return resp.json()
        except requests.exceptions.RequestException:
            pass
        self._local_toggles.update(toggles)
        self._local_toggles["updated_by"] = self.username or "admin_user"
        self._local_toggles["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.log_audit_event("COMMAND_TOGGLE_UPDATE", f"Updated war-room toggles: {toggles}")
        return dict(self._local_toggles)

    def get_audit_logs(
        self,
        role: Optional[str] = None,
        action: Optional[str] = None,
    ) -> List[dict]:
        params: Dict[str, Any] = {}
        if role:
            params["role"] = role
        if action:
            params["action"] = action
        try:
            response = requests.get(
                f"{self.base_url}/audit-logs",
                headers=self._get_headers(),
                params=params,
                timeout=2,
            )
            if response.status_code == 200:
                return response.json()
        except requests.exceptions.RequestException:
            pass

        rng = random.Random(303)
        actors = [
            ("admin_user", "ADMIN"),
            ("clinician_user", "CLINICIAN"),
            ("staff_user", "RECEPTION"),
            ("vision_edge_node", "SERVICE_ACCOUNT"),
        ]
        actions = [
            ("AUTH_LOGIN_SUCCESS", "JWT Bearer token issued (200 OK)"),
            ("EXPORT_PATIENT_CSV", "Downloaded compliance patient directory CSV"),
            ("GENERATE_EXEC_PDF", "Compiled Executive SLA Audit PDF Brief"),
            ("VISION_TELEMETRY_SYNC", "Pushed YOLOv8 waiting room dwell-time snapshot"),
            ("INVOICE_STATUS_UPDATE", "Updated invoice #184 status to PAID"),
            ("CLAIM_ADJUDICATION_SYNC", "Synced batch insurance claim statuses"),
        ]

        logs = []
        base_time = datetime.now()
        for i in range(1, 61):
            actor, actor_role = rng.choice(actors)
            action_code, detail = rng.choice(actions)
            ts = base_time - timedelta(minutes=i * rng.randint(7, 25))
            logs.append(
                {
                    "event_id": f"AUD-{1000 + i}",
                    "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                    "actor": actor,
                    "role": actor_role,
                    "action": action_code,
                    "ip_address": f"192.168.1.{rng.randint(10, 95)}",
                    "details": detail,
                }
            )
        logs = list(self._local_audit_events) + logs
        if role:
            logs = [entry for entry in logs if entry["role"].upper() == role.upper()]
        if action:
            logs = [entry for entry in logs if entry["action"].upper() == action.upper()]
        return logs

    def update_appointment_status(self, appointment_id: int, new_status: str) -> dict:
        try:
            response = requests.patch(
                f"{self.base_url}/appointments/{appointment_id}",
                headers=self._get_headers(),
                json={"status": new_status},
                timeout=2,
            )
            if response.status_code == 200:
                return response.json()
            return {"error": response.json().get("detail", "Update rejected"), "status": "ERROR"}
        except requests.exceptions.RequestException:
            pass

        self._appt_overrides[int(appointment_id)] = new_status
        self.log_audit_event("UPDATE_APPOINTMENT", f"Updated appointment #{appointment_id} to {new_status}")
        return {"appointment_id": int(appointment_id), "status": new_status, "mode": "STANDALONE_FALLBACK"}

    def update_invoice_status(self, invoice_id: int, new_status: str) -> dict:
        if not self.is_admin():
            return {"error": "Admin privileges required", "status": "FORBIDDEN"}
        try:
            response = requests.patch(
                f"{self.base_url}/invoices/{invoice_id}",
                headers=self._get_headers(),
                json={"status": new_status},
                timeout=2,
            )
            if response.status_code == 200:
                return response.json()
            return {"error": response.json().get("detail", "Update rejected"), "status": "ERROR"}
        except requests.exceptions.RequestException:
            pass

        self._invoice_overrides[int(invoice_id)] = new_status
        self.log_audit_event("INVOICE_STATUS_UPDATE", f"Updated invoice #{invoice_id} status to {new_status}")
        return {"invoice_id": int(invoice_id), "status": new_status, "mode": "STANDALONE_FALLBACK"}

    def update_claim_status(self, claim_id: int, new_status: str) -> dict:
        if not self.is_admin():
            return {"error": "Admin privileges required", "status": "FORBIDDEN"}
        try:
            response = requests.patch(
                f"{self.base_url}/claims/{claim_id}",
                headers=self._get_headers(),
                json={"status": new_status},
                timeout=2,
            )
            if response.status_code == 200:
                return response.json()
            return {"error": response.json().get("detail", "Update rejected"), "status": "ERROR"}
        except requests.exceptions.RequestException:
            pass

        self._claim_overrides[int(claim_id)] = new_status
        self.log_audit_event("CLAIM_ADJUDICATION_SYNC", f"Updated claim #{claim_id} status to {new_status}")
        return {"claim_id": int(claim_id), "status": new_status, "mode": "STANDALONE_FALLBACK"}

    def log_audit_event(self, action: str, details: str) -> dict:
        try:
            response = requests.post(
                f"{self.base_url}/audit-logs",
                headers=self._get_headers(),
                json={"action": action, "details": details},
                timeout=2,
            )
            if response.status_code == 201:
                return response.json()
        except requests.exceptions.RequestException:
            pass

        event = {
            "event_id": f"AUD-LOC-{len(self._local_audit_events) + 1}",
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "actor": self.username or "admin_user",
            "role": (self.role or "ADMIN").upper(),
            "action": action.upper(),
            "ip_address": "127.0.0.1",
            "details": details,
        }
        self._local_audit_events.insert(0, event)
        return event

    def get_metrics_summary(self) -> dict:
        try:
            response = requests.get(
                f"{self.base_url}/metrics/summary",
                headers=self._get_headers(),
                timeout=2,
            )
            if response.status_code == 200:
                return response.json()
        except requests.exceptions.RequestException:
            pass

        return {
            "version": APP_VERSION,
            "total_requests": 0,
            "avg_latency_ms": 14.2,
            "p95_latency_ms": 22.8,
            "persisted_audit_events": len(self._local_audit_events),
            "db_connected": False,
        }
