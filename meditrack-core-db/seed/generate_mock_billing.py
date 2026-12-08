from datetime import datetime, timedelta
from pathlib import Path
import random
from typing import Optional

INVOICE_STATUSES = ["ISSUED", "PAID", "PAID", "PAID", "CANCELLED"]
CLAIM_STATUSES = ["SUBMITTED", "PENDING", "APPROVED", "APPROVED", "REJECTED"]
BILLING_CODES = ["CONSULT-001", "LAB-DENTAL-02", "DIAG-PANEL-04", "PROC-BASIC-11"]


def generate_billing_seed(invoice_count: int = 400, output_path: Optional[Path] = None) -> Path:
    seed_dir = Path(__file__).resolve().parent
    target = output_path or (seed_dir / "mock_billing.sql")
    rng = random.Random(101)
    now = datetime.now()

    with open(target, "w", encoding="utf-8") as f:
        f.write("-- Synthetic Invoices\n")
        f.write(
            "INSERT INTO invoices (invoice_id, patient_id, appointment_id, amount, "
            "status, issued_date, paid_date) VALUES\n"
        )
        inv_lines = []
        for i in range(1, invoice_count + 1):
            p_id = rng.randint(1, 200)
            a_id = rng.randint(1, 450)
            amt = round(rng.uniform(50.0, 750.0), 2)
            st = rng.choice(INVOICE_STATUSES)
            issued_dt = now - timedelta(days=rng.randint(0, 75))
            paid_sql = f"'{(issued_dt + timedelta(days=2)).strftime('%Y-%m-%d %H:%M:%S')}'" if st == "PAID" else "NULL"
            inv_lines.append(
                f"({i}, {p_id}, {a_id}, {amt}, '{st}', '{issued_dt.strftime('%Y-%m-%d %H:%M:%S')}', {paid_sql})"
            )
        f.write(",\n".join(inv_lines) + ";\n\n")

        f.write("-- Synthetic Claims\n")
        f.write(
            "INSERT INTO claims (claim_id, invoice_id, claim_code, claim_amount, "
            "status, submission_date, adjudicated_date) VALUES\n"
        )
        claim_lines = []
        for c_id in range(1, 251):
            inv_id = rng.randint(1, invoice_count)
            code = rng.choice(BILLING_CODES)
            amt = round(rng.uniform(40.0, 500.0), 2)
            st = rng.choice(CLAIM_STATUSES)
            sub_dt = now - timedelta(days=rng.randint(0, 75))
            adj_sql = (
                f"'{(sub_dt + timedelta(days=5)).strftime('%Y-%m-%d %H:%M:%S')}'"
                if st in {"APPROVED", "REJECTED"}
                else "NULL"
            )
            claim_lines.append(
                f"({c_id}, {inv_id}, '{code}', {amt}, '{st}', '{sub_dt.strftime('%Y-%m-%d %H:%M:%S')}', {adj_sql})"
            )
        f.write(",\n".join(claim_lines) + ";\n")

    print(f"Generated {invoice_count} invoices and 250 claims at {target}.")
    return target


if __name__ == "__main__":
    generate_billing_seed()
