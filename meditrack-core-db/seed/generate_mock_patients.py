from datetime import date, datetime, timedelta
from pathlib import Path
import random
from typing import Optional

DEPARTMENTS = [
    ("General OPD", "General outpatient consultation and primary care"),
    ("Dental", "Dental surgery, hygiene, and orthodontics"),
    ("Diagnostics", "Pathology lab, imaging, and diagnostic panels"),
    ("Pharmacy", "Clinical pharmacy dispensing and medication review"),
]

STAFF_SPECS = [
    (1, 1, "Ayesha", "Rahman", "Senior Physician", "Morning", "ON_DUTY", 18),
    (2, 1, "Vikram", "Rao", "General Practitioner", "Morning", "ON_DUTY", 18),
    (3, 1, "Meera", "Nair", "General Practitioner", "Afternoon", "ON_DUTY", 18),
    (4, 1, "Arjun", "Joshi", "Attending Physician", "Evening", "ON_CALL", 18),
    (5, 2, "Sana", "Khan", "Chief Dental Surgeon", "Morning", "ON_DUTY", 15),
    (6, 2, "Rohan", "Verma", "Orthodontist", "Afternoon", "ON_DUTY", 15),
    (7, 2, "Priya", "Iyer", "Dental Hygienist", "Evening", "OFF_SHIFT", 12),
    (8, 3, "Kabir", "Patel", "Diagnostic Pathologist", "Morning", "ON_DUTY", 20),
    (9, 3, "Diya", "Das", "Radiologist", "Afternoon", "ON_DUTY", 20),
    (10, 3, "Vivaan", "Sharma", "Lab Specialist", "Evening", "ON_CALL", 18),
    (11, 4, "Ananya", "Reddy", "Lead Clinical Pharmacist", "Morning", "ON_DUTY", 24),
    (12, 4, "Aditya", "Menon", "Dispensing Pharmacist", "Afternoon", "ON_DUTY", 24),
]

FIRST_NAMES = ["Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Riya", "Aadhya", "Ananya", "Diya"]
LAST_NAMES = ["Sharma", "Verma", "Patel", "Reddy", "Nair", "Iyer", "Khan", "Rao", "Das", "Joshi"]


def generate_org_seed(output_path: Optional[Path] = None) -> Path:
    seed_dir = Path(__file__).resolve().parent
    target = output_path or (seed_dir / "mock_org_and_appointments.sql")
    rng = random.Random(42)
    now = datetime.now().replace(minute=0, second=0, microsecond=0)

    with open(target, "w", encoding="utf-8") as f:
        f.write("-- Synthetic Patients Seed (200 patients)\n")
        f.write("INSERT INTO patients (patient_id, first_name, last_name, date_of_birth, contact_number) VALUES\n")
        pat_lines = []
        for p_id in range(1, 201):
            dob = date(rng.randint(1960, 2005), rng.randint(1, 12), rng.randint(1, 28))
            pat_lines.append(
                f"({p_id}, '{rng.choice(FIRST_NAMES)}', '{rng.choice(LAST_NAMES)}', "
                f"'{dob.isoformat()}', '+91-98{10000000 + p_id:08d}')"
            )
        f.write(",\n".join(pat_lines) + ";\n\n")

        f.write("-- Departments Seed\n")
        f.write("INSERT INTO departments (department_id, name, description) VALUES\n")
        dept_lines = [f"({idx}, '{name}', '{desc}')" for idx, (name, desc) in enumerate(DEPARTMENTS, start=1)]
        f.write(",\n".join(dept_lines) + ";\n\n")

        f.write("-- Staff Seed\n")
        f.write(
            "INSERT INTO staff (staff_id, department_id, first_name, last_name, role, email, "
            "shift, shift_status, max_capacity) VALUES\n"
        )
        staff_lines = []
        for s_id, d_id, fn, ln, role, shift, s_status, cap in STAFF_SPECS:
            email = f"{fn.lower()}.{ln.lower()}.{s_id}@checklife-synthetic.internal"
            staff_lines.append(
                f"({s_id}, {d_id}, '{fn}', '{ln}', '{role}', '{email}', '{shift}', '{s_status}', {cap})"
            )
        f.write(",\n".join(staff_lines) + ";\n\n")

        dept_by_id = {idx: name for idx, (name, _) in enumerate(DEPARTMENTS, start=1)}
        active_staff = [s[0] for s in STAFF_SPECS if s[6] != "OFF_SHIFT"]
        dept_for_staff = {s[0]: dept_by_id[s[1]] for s in STAFF_SPECS}

        f.write("-- Appointments Seed (450 historical + 120 upcoming 14-day schedule)\n")
        f.write(
            "INSERT INTO appointments (patient_id, staff_id, scheduled_time, status, "
            "department, lead_time_days, prior_no_show_count, sms_reminder_sent) VALUES\n"
        )
        appt_lines = []
        for idx in range(570):
            if idx < 450:
                day_offset = -rng.randint(0, 60)
                hour = rng.randint(8, 17)
                lead_days = rng.randint(1, 35)
                prior_ns = rng.choice([0, 0, 0, 1, 1, 2, 3])
                sms_sent = rng.random() < 0.72
                risk_score = 0.03 * lead_days + 0.55 * prior_ns - (1.0 if sms_sent else 0.0)
                if risk_score > 1.35:
                    st = "NO_SHOW"
                elif rng.random() < 0.08:
                    st = "CANCELLED"
                else:
                    st = "COMPLETED"
                sid = rng.choice([s[0] for s in STAFF_SPECS])
            else:
                day_offset = rng.randint(1, 14)
                hour = rng.randint(8, 17)
                lead_days = rng.randint(2, 38)
                prior_ns = rng.choice([0, 0, 1, 1, 2, 3, 4])
                sms_sent = rng.random() < 0.65
                st = "SCHEDULED"
                sid = rng.choice(active_staff)

            sched_dt = (now + timedelta(days=day_offset)).replace(hour=hour, minute=rng.choice([0, 15, 30, 45]))
            dept = dept_for_staff[sid]
            appt_lines.append(
                f"({rng.randint(1, 200)}, {sid}, '{sched_dt.strftime('%Y-%m-%d %H:%M:%S')}', '{st}', "
                f"'{dept}', {lead_days}, {prior_ns}, {'TRUE' if sms_sent else 'FALSE'})"
            )
        f.write(",\n".join(appt_lines) + ";\n")

    print(f"Success: Generated 200 patients, 4 departments, 12 staff, and 570 appointments at {target}.")
    return target


if __name__ == "__main__":
    generate_org_seed()
