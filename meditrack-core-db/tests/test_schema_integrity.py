from pathlib import Path
import re
import sys

DB_ROOT = Path(__file__).resolve().parent.parent
if str(DB_ROOT) not in sys.path:
    sys.path.insert(0, str(DB_ROOT))

SCHEMA_DIR = DB_ROOT / "schema"
ALEMBIC_DIR = DB_ROOT / "alembic"


def _combined_schema_sql() -> str:
    sql_files = sorted(SCHEMA_DIR.glob("*.sql"))
    assert len(sql_files) >= 7, "Expected schema migrations 001 through 007"
    return "\n".join(f.read_text(encoding="utf-8") for f in sql_files)


def test_required_tables_and_views_defined():
    sql = _combined_schema_sql()
    expected_tables = [
        "patients",
        "visits",
        "departments",
        "staff",
        "appointments",
        "invoices",
        "claims",
        "audit_logs",
        "operational_toggles",
    ]
    for table in expected_tables:
        assert re.search(rf"CREATE TABLE\s+(?:IF NOT EXISTS\s+)?{table}\b", sql, re.IGNORECASE), (
            f"Missing CREATE TABLE for {table}"
        )

    for view in ("view_daily_visit_summary", "view_department_utilization", "view_daily_appointment_summary"):
        assert f"VIEW {view}" in sql, f"Missing analytical view {view}"


def test_enum_types_and_check_constraints():
    sql = _combined_schema_sql()
    assert "CREATE TYPE invoice_status AS ENUM ('DRAFT', 'ISSUED', 'PAID', 'CANCELLED')" in sql
    assert "CREATE TYPE claim_status AS ENUM ('SUBMITTED', 'PENDING', 'APPROVED', 'REJECTED')" in sql
    assert "CHECK (amount >= 0)" in sql
    assert "CHECK (claim_amount >= 0)" in sql


def test_alembic_layout_integrity():
    assert (ALEMBIC_DIR / "env.py").is_file(), "alembic/env.py must live in alembic/ root"
    assert not (ALEMBIC_DIR / "versions" / "env.py").exists(), "env.py must not be inside alembic/versions/"
    assert (ALEMBIC_DIR / "script.py.mako").is_file()
    versions = sorted((ALEMBIC_DIR / "versions").glob("*.py"))
    assert len(versions) >= 2


def test_seed_generators_emit_valid_sql(tmp_path):
    from seed.generate_mock_billing import generate_billing_seed
    from seed.generate_mock_patients import generate_org_seed

    org_sql = generate_org_seed(output_path=tmp_path / "org.sql").read_text(encoding="utf-8")
    bill_sql = generate_billing_seed(invoice_count=25, output_path=tmp_path / "billing.sql").read_text(encoding="utf-8")

    assert "INSERT INTO patients" in org_sql
    assert "INSERT INTO appointments" in org_sql
    assert "General OPD" in org_sql
    assert "INSERT INTO invoices" in bill_sql
    assert "INSERT INTO claims" in bill_sql
