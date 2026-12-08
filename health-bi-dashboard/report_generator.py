from datetime import datetime
from typing import Optional

from fpdf import FPDF


def _latin1_safe(value: object) -> str:
    """Normalizes strings to Latin-1 so core Helvetica PDF fonts never raise encoding errors."""
    return str(value).encode("latin-1", errors="replace").decode("latin-1")


class MeditrackExecutivePDF(FPDF):

    def header(self):
        self.set_font("Helvetica", "B", 15)
        self.cell(
            0, 8,
            "CHECKLIFE HEALTH CARE SERVICES",
            new_x="LMARGIN",
            new_y="NEXT",
            align="C",
        )

        self.set_font("Helvetica", "", 10)
        self.cell(
            0, 6,
            "Meditrack v3.2 Automated Executive Audit & Predictive Telemetry Brief",
            new_x="LMARGIN",
            new_y="NEXT",
            align="C",
        )

        self.ln(4)
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(6)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.cell(
            0, 10,
            f"Confidential - Internal Operations | Page {self.page_no()}/{{nb}}",
            align="C",
        )


def evaluate_operational_alerts(metrics: dict) -> list:
    """Checks operational, financial, and vision metrics against clinical SLA thresholds."""
    alerts = []

    if metrics.get("no_show_rate", 0) > 15.0:
        alerts.append(
            f"[OPS WARNING] Appointment no-show rate "
            f"({metrics['no_show_rate']:.1f}%) exceeds the 15.0% SLA target."
        )

    if metrics.get("claim_rejection_rate", 0) > 12.0:
        alerts.append(
            f"[FINANCE ALERT] Insurance claim rejection rate "
            f"({metrics['claim_rejection_rate']:.1f}%) exceeds 12.0% threshold."
        )

    if metrics.get("avg_wait_sec", 0) > 60.0:
        alerts.append(
            f"[VISION CONGESTION] Waiting room mean dwell time "
            f"({metrics['avg_wait_sec']:.1f}s) exceeded 60.0s threshold."
        )

    if not alerts:
        alerts.append(
            "[ALL CLEAR] All clinical, financial, and waiting-room "
            "metrics are within nominal parameters."
        )

    return alerts


def _resolve_forecast_payload(forecast_data: Optional[dict]) -> dict:
    """Returns supplied ML forecast payload or computes deterministic ML defaults."""
    if forecast_data and forecast_data.get("daily_forecast"):
        return forecast_data
    from ml_forecaster import run_predictive_pipeline

    return run_predictive_pipeline()


def _render_section_line(pdf: FPDF, text: str) -> None:
    pdf.cell(0, 6, _latin1_safe(text), new_x="LMARGIN", new_y="NEXT")


def _render_forecast_table(pdf: FPDF, forecast_days: list, overbooking_rows: list) -> None:
    """Renders an embedded multi-day ML forecast and staffing capacity summary table."""
    overbook_by_date = {row["date"]: row.get("recommended_overbook_slots", 0) for row in overbooking_rows}
    col_specs = [
        ("Date", 26),
        ("Day", 25),
        ("Arrivals", 21),
        ("95% CI", 26),
        ("Peak Window", 34),
        ("Clinicians", 26),
        ("Overbook", 32),
    ]

    pdf.set_font("Helvetica", "B", 9)
    pdf.set_fill_color(230, 238, 248)
    for idx, (label, width) in enumerate(col_specs):
        is_last = idx == len(col_specs) - 1
        pdf.cell(
            width,
            7,
            label,
            border=1,
            fill=True,
            align="C",
            new_x="LMARGIN" if is_last else "RIGHT",
            new_y="NEXT" if is_last else "TOP",
        )

    pdf.set_font("Helvetica", "", 9)
    for day in forecast_days[:14]:
        date_str = str(day.get("date", ""))
        ci_text = f"{day.get('lower_95', 0)}-{day.get('upper_95', 0)}"
        row_vals = [
            date_str,
            str(day.get("day_name", ""))[:9],
            str(day.get("predicted_arrivals", 0)),
            ci_text,
            str(day.get("peak_hour_window", "10:00 - 12:00")),
            str(day.get("required_clinicians", 2)),
            f"+{overbook_by_date.get(date_str, 0)} slots",
        ]
        for idx, (val, (_, width)) in enumerate(zip(row_vals, col_specs)):
            is_last = idx == len(col_specs) - 1
            pdf.cell(
                width,
                6,
                _latin1_safe(val),
                border=1,
                align="C",
                new_x="LMARGIN" if is_last else "RIGHT",
                new_y="NEXT" if is_last else "TOP",
            )


def _render_section_5_ml_forecast(pdf: FPDF, forecast_payload: dict) -> None:
    """Adds Section 5 with ML forecast table, no-show risk summary, and staffing advice."""
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 12)
    horizon_n = len(forecast_payload.get("daily_forecast", [])) or 7
    pdf.cell(
        0, 8,
        f"5. {horizon_n}-Day ML Footfall Forecast, No-Show Risk & Staffing Capacity",
        new_x="LMARGIN",
        new_y="NEXT",
    )

    daily_forecast = forecast_payload.get("daily_forecast", [])
    overbooking_rows = forecast_payload.get("overbooking_recommendations", [])
    ns_summary = forecast_payload.get("no_show_summary", {})
    tier_counts = ns_summary.get("tier_counts", {})

    total_proj = sum(int(day.get("predicted_arrivals", 0)) for day in daily_forecast)
    peak_staff = max([int(day.get("required_clinicians", 2)) for day in daily_forecast], default=2)
    total_overbook = sum(int(row.get("recommended_overbook_slots", 0)) for row in overbooking_rows)
    avg_ns_pct = float(ns_summary.get("avg_no_show_probability", 0.0)) * 100.0

    pdf.set_font("Helvetica", "", 10)
    _render_section_line(
        pdf,
        f"   - Projected {horizon_n}-Day Patient Arrivals: {total_proj} | Peak Clinicians Needed: {peak_staff} (1:18 SLA)",
    )
    _render_section_line(
        pdf,
        f"   - High-Risk No-Show Queue: {tier_counts.get('HIGH', 0)} HIGH / "
        f"{tier_counts.get('MEDIUM', 0)} MEDIUM / {tier_counts.get('LOW', 0)} LOW "
        f"(Mean Risk: {avg_ns_pct:.1f}%)",
    )
    _render_section_line(
        pdf,
        f"   - Recommended {horizon_n}-Day Safe Overbooking Buffer: +{total_overbook} total slots within room capacity",
    )
    pdf.ln(3)

    _render_forecast_table(pdf, daily_forecast, overbooking_rows)

    pdf.ln(3)
    pdf.set_font("Helvetica", "I", 9)
    pdf.multi_cell(
        0,
        5,
        _latin1_safe(
            "Capacity Recommendation: Maintain minimum 2 clinicians on weekend shifts, allocate "
            f"up to {peak_staff} active clinicians on peak weekday mornings, and prioritize phone "
            "confirmation for HIGH-tier no-show appointments."
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )


def generate_executive_pdf_bytes(
    metrics: dict,
    alerts: list,
    forecast_data: Optional[dict] = None,
) -> bytes:
    """Compiles the executive summary PDF and returns raw bytes for Streamlit download."""
    pdf = MeditrackExecutivePDF()
    pdf.alias_nb_pages()
    pdf.add_page()

    pdf.set_font("Helvetica", "", 10)
    _render_section_line(pdf, f"Report Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    _render_section_line(pdf, "Scope: Consolidated Clinical Operations, Billing, Vision Telemetry & ML Forecast")
    pdf.ln(4)

    # Section 1: Clinical & Footfall KPIs
    pdf.set_font("Helvetica", "B", 12)
    _render_section_line(pdf, "1. Clinical Operations & Scheduling Summary")
    pdf.set_font("Helvetica", "", 10)
    _render_section_line(pdf, f"   - Total Registered Patients: {metrics.get('total_patients', 0)}")
    _render_section_line(pdf, f"   - Total Appointments Logged: {metrics.get('total_appointments', 0)}")
    _render_section_line(pdf, f"   - Consultation Completion Rate: {metrics.get('completion_rate', 0.0):.1f}%")
    _render_section_line(pdf, f"   - Appointment No-Show Rate: {metrics.get('no_show_rate', 0.0):.1f}%")
    pdf.ln(4)

    # Section 2: Financial & Claims Performance
    pdf.set_font("Helvetica", "B", 12)
    _render_section_line(pdf, "2. Revenue & Claim Adjudication Summary")
    pdf.set_font("Helvetica", "", 10)
    _render_section_line(pdf, f"   - Total Collected Revenue (PAID): ${metrics.get('paid_revenue', 0.0):,.2f}")
    _render_section_line(pdf, f"   - Outstanding Invoices (ISSUED): ${metrics.get('pending_revenue', 0.0):,.2f}")
    _render_section_line(pdf, f"   - Total Claims Processed: {metrics.get('total_claims', 0)}")
    _render_section_line(pdf, f"   - Claim Rejection Rate: {metrics.get('claim_rejection_rate', 0.0):.1f}%")
    pdf.ln(4)

    # Section 3: Computer Vision Waiting Room Telemetry
    pdf.set_font("Helvetica", "B", 12)
    _render_section_line(pdf, "3. YOLOv8 Waiting Room & Dwell-Time Telemetry")
    pdf.set_font("Helvetica", "", 10)
    _render_section_line(pdf, f"   - Cumulative Doorway Entries: {metrics.get('vision_entries', 0)}")
    _render_section_line(pdf, f"   - Peak Waiting Room Occupancy: {metrics.get('peak_occupancy', 0)} Patients")
    _render_section_line(pdf, f"   - Mean Patient Waiting Dwell Time: {metrics.get('avg_wait_sec', 0.0):.1f} seconds")
    pdf.ln(4)

    # Section 4: Automated Threshold Alerts
    pdf.set_font("Helvetica", "B", 12)
    _render_section_line(pdf, "4. Automated SLA & Threshold Audit Alerts")
    pdf.set_font("Helvetica", "", 10)
    for alert in alerts:
        pdf.multi_cell(0, 6, _latin1_safe(f"   * {alert}"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

    # Section 5: Multi-Day ML Footfall Forecast, High-Risk No-Show & Staffing Capacity
    forecast_payload = _resolve_forecast_payload(forecast_data)
    _render_section_5_ml_forecast(pdf, forecast_payload)

    return bytes(pdf.output())
