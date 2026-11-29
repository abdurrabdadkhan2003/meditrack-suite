import csv
import os
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV_PATH = os.getenv(
    "VISION_LOG_CSV_PATH",
    os.path.join(MODULE_DIR, "logs", "vision_occupancy_log.csv"),
)


def generate_synthetic_vision_rows(hours: int = 10, seed: int = 77) -> List[dict]:
    """Generates realistic multi-hour waiting-room occupancy and dwell-time logs."""
    rng = np.random.default_rng(seed)
    base_dt = datetime(2026, 11, 27, 8, 0, 0)
    rows: List[dict] = []
    cumulative_entries = 0
    cumulative_exits = 0

    for step in range(hours * 6):
        ts = base_dt + timedelta(minutes=step * 10)
        hour = ts.hour
        is_peak = (10 <= hour <= 12) or (15 <= hour <= 16)
        step_in = int(rng.integers(3, 8)) if is_peak else int(rng.integers(1, 4))
        step_out = int(rng.integers(1, 6)) if is_peak else int(rng.integers(1, 4))

        cumulative_entries += step_in
        cumulative_exits = min(cumulative_entries, cumulative_exits + step_out)
        occupancy = max(1, min(18, (cumulative_entries - cumulative_exits) % 16 + (5 if is_peak else 1)))
        dwell_base = 52.0 if is_peak else 28.0
        dwell_sec = round(float(max(8.0, dwell_base + rng.normal(0, 14.0))), 1)

        rows.append(
            {
                "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "entries": cumulative_entries,
                "exits": cumulative_exits,
                "occupancy": occupancy,
                "dwell_sec": dwell_sec,
            }
        )
    return rows


def write_synthetic_vision_csv(csv_path: str = DEFAULT_CSV_PATH, hours: int = 10, seed: int = 77) -> str:
    """Writes deterministic synthetic vision logs to disk if missing or empty."""
    os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)
    rows = generate_synthetic_vision_rows(hours=hours, seed=seed)
    with open(csv_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp", "entries", "exits", "occupancy", "dwell_sec"])
        writer.writeheader()
        writer.writerows(rows)
    return csv_path


def append_vision_telemetry_row(
    entries: int,
    exits: int,
    occupancy: int,
    dwell_sec: float,
    csv_path: str = DEFAULT_CSV_PATH,
) -> None:
    """Appends a live YOLOv8 telemetry snapshot row to the vision CSV log."""
    os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)
    file_exists = os.path.exists(csv_path) and os.path.getsize(csv_path) > 0
    with open(csv_path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp", "entries", "exits", "occupancy", "dwell_sec"])
        if not file_exists:
            writer.writeheader()
        writer.writerow(
            {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "entries": int(entries),
                "exits": int(exits),
                "occupancy": int(occupancy),
                "dwell_sec": round(float(dwell_sec), 1),
            }
        )


def _load_vision_dataframe(csv_path: Optional[str] = None) -> tuple:
    target = csv_path or DEFAULT_CSV_PATH
    if os.path.exists(target) and os.path.getsize(target) > 0:
        df = pd.read_csv(target)
        if not df.empty:
            return df, "CSV_LOG"
    rows = generate_synthetic_vision_rows(hours=10, seed=77)
    return pd.DataFrame(rows), "SYNTHETIC_FALLBACK"


def _compute_hourly_bucket(hour: int, group: pd.DataFrame) -> dict:
    """Aggregates hourly footfall, occupancy, and 95th-percentile dwell time."""
    entries_delta = max(0, int(group["entries"].max() - group["entries"].min()))
    exits_delta = max(0, int(group["exits"].max() - group["exits"].min()))
    if entries_delta == 0 and len(group) == 1:
        entries_delta = int(group["entries"].iloc[0])
        exits_delta = int(group["exits"].iloc[0])

    dwell_series = group["dwell_sec"].astype(float)
    return {
        "hour": int(hour),
        "hour_label": f"{int(hour):02d}:00 - {(int(hour) + 1) % 24:02d}:00",
        "entries_count": entries_delta,
        "exits_count": exits_delta,
        "avg_occupancy": round(float(group["occupancy"].mean()), 1),
        "peak_occupancy": int(group["occupancy"].max()),
        "mean_dwell_sec": round(float(dwell_series.mean()), 1),
        "p95_dwell_sec": round(float(np.percentile(dwell_series, 95)), 1),
    }


def aggregate_vision_analytics(
    csv_path: Optional[str] = None,
    dwell_threshold_sec: float = 60.0,
) -> Dict[str, object]:
    """Computes hourly footfall, p95 dwell times, and congestion peak windows from Vision logs."""
    df, source_mode = _load_vision_dataframe(csv_path=csv_path)

    if "dwell_sec" not in df.columns and "avg_wait_sec" in df.columns:
        df["dwell_sec"] = df["avg_wait_sec"]

    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp")
    df["hour"] = df["timestamp"].dt.hour

    hourly_distribution = [
        _compute_hourly_bucket(hour, group)
        for hour, group in df.groupby("hour", sort=True)
    ]

    peak_bucket = max(hourly_distribution, key=lambda b: (b["avg_occupancy"], b["p95_dwell_sec"]))
    congestion_windows = [
        bucket["hour_label"]
        for bucket in hourly_distribution
        if bucket["p95_dwell_sec"] > dwell_threshold_sec or bucket["avg_occupancy"] >= 10.0
    ]

    dwell_all = df["dwell_sec"].astype(float)
    return {
        "source_mode": source_mode,
        "hourly_distribution": hourly_distribution,
        "overall_metrics": {
            "total_records": int(len(df)),
            "total_entries": int(df["entries"].max()),
            "total_exits": int(df["exits"].max()),
            "peak_occupancy": int(df["occupancy"].max()),
            "mean_dwell_sec": round(float(dwell_all.mean()), 1),
            "p95_dwell_sec": round(float(np.percentile(dwell_all, 95)), 1),
            "peak_hour_window": peak_bucket["hour_label"],
            "congestion_peak_windows": congestion_windows,
        },
    }
