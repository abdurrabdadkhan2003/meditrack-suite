import os
from pathlib import Path
import subprocess
import sys


def reset_database() -> None:
    db_dir = Path(__file__).resolve().parent
    seed_dir = db_dir / "seed"
    print("--- Meditrack Core DB Reset ---")
    print("[*] Environment: DEVELOPMENT (100% Synthetic Data)")

    if os.getenv("RUN_ALEMBIC", "0") == "1":
        print("[*] Running Alembic schema migrations...")
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=db_dir, check=True)
        print("[-] Migrations applied successfully.")

    print("[*] Generating synthetic patients, staff, and 2-week updated appointments SQL...")
    subprocess.run([sys.executable, str(seed_dir / "generate_mock_patients.py")], cwd=db_dir, check=True)

    print("[*] Generating synthetic billing and claims SQL...")
    subprocess.run([sys.executable, str(seed_dir / "generate_mock_billing.py")], cwd=db_dir, check=True)

    print("--- Reset Complete! Database seed artifacts are ready for integration. ---")


if __name__ == "__main__":
    reset_database()
