import csv
from datetime import date, datetime, timedelta
import os
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV_PATH = os.getenv(
    "VISION_LOG_CSV_PATH",
    os.path.join(MODULE_DIR, "logs", "vision_occupancy_log.csv"),
)


def _simulate_day_rows(
    day_date: date,
    hours: int,
    rng: np.random.Generator,
) -> List[dict]:
    """Generates one clinic day of 10-minute waiting-room telemetry rows."""
    base_dt = datetime.combine(day_date, datetime.min.time()).replace(hour=8, minute=0, second=0)
    is_weekend = day_date.weekday() >= 5
    rows: List[dict] = []
    cumulative_entries = 0
    cumulative_exits = 0

    for step in range(hours * 6):
        ts = base_dt + timedelta(minutes=step * 10)
        hour = ts.hour
        is_peak = (10 <= hour <= 12) or (15 <= hour <= 16)
        if is_weekend:
            step_in = int(rng.integers(1, 5)) if is_peak else int(rng.integers(1, 3))
            step_out = int(rng.integers(1, 4))
        else:
            step_in = int(rng.integers(3, 8)) if is_peak else int(rng.integers(1, 4))
            step_out = int(rng.integers(1, 6)) if is_peak else int(rng.integers(1, 4))

        cumulative_entries += step_in
        cumulative_exits = min(cumulative_entries, cumulative_exits + step_out)
        peak_bonus = 3 if is_weekend else 5
        occupancy = max(1, min(18, (cumulative_entries - cumulative_exits) % 15 + (peak_bonus if is_peak else 1)))
        dwell_base = (44.0 if is_weekend else 54.0) if is_peak else 28.0
        dwell_sec = round(float(max(8.0, dwell_base + rng.normal(0, 12.0))), 1)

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


def generate_synthetic_vision_rows(
    hours: int = 10,
    days: int = 1,
    seed: int = 77,
    end_date: Optional[datetime] = None,
) -> List[dict]:
    """Generates realistic single-day or multi-day waiting-room occupancy and dwell-time logs."""
    rng = np.random.default_rng(seed)
    anchor_day = (end_date or datetime.now()).date()
    start_day = anchor_day - timedelta(days=max(1, days) - 1)
    rows: List[dict] = []
    for day_offset in range(max(1, days)):
        cur_day = start_day + timedelta(days=day_offset)
        rows.extend(_simulate_day_rows(cur_day, hours=hours, rng=rng))
    return rows


def write_synthetic_vision_csv(
    csv_path: Optional[str] = None,
    hours: int = 10,
    days: int = 14,
    seed: int = 77,
) -> str:
    """Writes deterministic 14-day synthetic vision logs to disk."""
    target = csv_path or DEFAULT_CSV_PATH
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    rows = generate_synthetic_vision_rows(hours=hours, days=days, seed=seed)
    with open(target, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp", "entries", "exits", "occupancy", "dwell_sec"])
        writer.writeheader()
        writer.writerows(rows)
    return target


def append_vision_telemetry_row(
    entries: int,
    exits: int,
    occupancy: int,
    dwell_sec: float,
    csv_path: Optional[str] = None,
) -> None:
    """Appends a live YOLOv8 telemetry snapshot row to the vision CSV log."""
    target = csv_path or DEFAULT_CSV_PATH
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    file_exists = os.path.exists(target) and os.path.getsize(target) > 0
    with open(target, "a", newline="", encoding="utf-8") as handle:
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
    rows = generate_synthetic_vision_rows(hours=10, days=1, seed=77)
    return pd.DataFrame(rows), "SYNTHETIC_FALLBACK"


def _compute_session_deltas(series: pd.Series) -> pd.Series:
    """Computes per-sample footfall increments while handling daily/session counter resets."""
    vals = pd.to_numeric(series, errors="coerce").fillna(0).astype(int)
    diffs = vals.diff()
    # First row or reset (< 0) contributes its current cumulative baseline
    deltas = diffs.where(diffs >= 0, vals)
    return deltas.clip(lower=0).astype(int)


def _compute_hourly_bucket(hour: int, group: pd.DataFrame) -> dict:
    """Aggregates hourly footfall, occupancy, and 95th-percentile dwell time."""
    dwell_series = group["dwell_sec"].astype(float)
    return {
        "hour": int(hour),
        "hour_label": f"{int(hour):02d}:00 - {(int(hour) + 1) % 24:02d}:00",
        "entries_count": int(group["entries_delta"].sum()),
        "exits_count": int(group["exits_delta"].sum()),
        "avg_occupancy": round(float(group["occupancy"].mean()), 1),
        "peak_occupancy": int(group["occupancy"].max()),
        "mean_dwell_sec": round(float(dwell_series.mean()), 1),
        "p95_dwell_sec": round(float(np.percentile(dwell_series, 95)), 1),
    }


def _compute_daily_distribution(df: pd.DataFrame) -> List[dict]:
    """Aggregates daily peak occupancy, total entries, and P95 dwell time across multi-day logs."""
    daily_rows = []
    for day_val, group in df.groupby("date_only", sort=True):
        dwell_s = group["dwell_sec"].astype(float)
        daily_rows.append(
            {
                "date": str(day_val),
                "entries_count": int(group["entries_delta"].sum()),
                "exits_count": int(group["exits_delta"].sum()),
                "avg_occupancy": round(float(group["occupancy"].mean()), 1),
                "peak_occupancy": int(group["occupancy"].max()),
                "mean_dwell_sec": round(float(dwell_s.mean()), 1),
                "p95_dwell_sec": round(float(np.percentile(dwell_s, 95)), 1),
            }
        )
    return daily_rows


def aggregate_vision_dataframe(
    df: pd.DataFrame,
    source_mode: str = "LIVE_STREAM",
    dwell_threshold_sec: float = 60.0,
) -> Dict[str, Any]:
    """Computes hourly footfall, daily trends, P95 dwell times, and peak congestion windows."""
    if df is None or df.empty:
        return {
            "source_mode": source_mode,
            "hourly_distribution": [],
            "daily_distribution": [],
            "overall_metrics": {
                "total_records": 0,
                "total_entries": 0,
                "total_exits": 0,
                "peak_occupancy": 0,
                "mean_dwell_sec": 0.0,
                "p95_dwell_sec": 0.0,
                "peak_hour_window": "N/A",
                "congestion_peak_windows": [],
            },
        }

    work = df.copy()
    if "dwell_sec" not in work.columns and "avg_wait_sec" in work.columns:
        work["dwell_sec"] = work["avg_wait_sec"]

    work["timestamp"] = pd.to_datetime(work["timestamp"])
    work = work.sort_values("timestamp").reset_index(drop=True)
    work["hour"] = work["timestamp"].dt.hour
    work["date_only"] = work["timestamp"].dt.date
    work["entries_delta"] = _compute_session_deltas(work["entries"])
    work["exits_delta"] = _compute_session_deltas(work["exits"])

    hourly_distribution = [
        _compute_hourly_bucket(hour, group)
        for hour, group in work.groupby("hour", sort=True)
    ]
    daily_distribution = _compute_daily_distribution(work)

    peak_bucket = max(hourly_distribution, key=lambda b: (b["avg_occupancy"], b["p95_dwell_sec"]))
    congestion_windows = [
        bucket["hour_label"]
        for bucket in hourly_distribution
        if bucket["p95_dwell_sec"] > dwell_threshold_sec or bucket["avg_occupancy"] >= 10.0
    ]

    dwell_all = work["dwell_sec"].astype(float)
    return {
        "source_mode": source_mode,
        "hourly_distribution": hourly_distribution,
        "daily_distribution": daily_distribution,
        "overall_metrics": {
            "total_records": int(len(work)),
            "total_entries": int(work["entries_delta"].sum()),
            "total_exits": int(work["exits_delta"].sum()),
            "peak_occupancy": int(work["occupancy"].max()),
            "mean_dwell_sec": round(float(dwell_all.mean()), 1),
            "p95_dwell_sec": round(float(np.percentile(dwell_all, 95)), 1),
            "peak_hour_window": peak_bucket["hour_label"],
            "congestion_peak_windows": congestion_windows,
        },
    }


def aggregate_vision_analytics(
    csv_path: Optional[str] = None,
    dwell_threshold_sec: float = 60.0,
) -> Dict[str, Any]:
    """Loads Vision CSV logs (or synthetic fallback) and computes hourly/daily analytics."""
    df, source_mode = _load_vision_dataframe(csv_path=csv_path)
    return aggregate_vision_dataframe(
        df,
        source_mode=source_mode,
        dwell_threshold_sec=dwell_threshold_sec,
    )
