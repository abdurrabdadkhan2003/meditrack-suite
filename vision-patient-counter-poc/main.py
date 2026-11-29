import argparse
from datetime import datetime
import os
import time
from typing import Optional

import cv2
import requests
from ultralytics import YOLO

from analytics_aggregator import aggregate_vision_analytics, append_vision_telemetry_row
from zone_analytics import ClinicZoneAnalytics


def sync_telemetry_to_api(api_url: Optional[str], metrics: dict) -> bool:
    """Posts a live YOLOv8 telemetry snapshot to Clinic Ops API /visits endpoint."""
    if not api_url:
        return False
    try:
        auth_resp = requests.post(
            f"{api_url}/login",
            data={"username": "admin_user", "password": "admin123"},
            timeout=2,
        )
        if auth_resp.status_code != 200:
            return False
        token = auth_resp.json().get("access_token")
        entries = int(metrics["total_footfall"])
        occupancy = int(metrics["current_occupancy"])
        exits = max(0, entries - occupancy)
        note = (
            f"Entries:{entries} | Exits:{exits} | "
            f"Occ:{occupancy} | AvgWait:{metrics['avg_wait_seconds']}s"
        )
        vis_resp = requests.post(
            f"{api_url}/visits",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "patient_id": 1,
                "visit_date": datetime.now().isoformat(),
                "reason_for_visit": "VISION_AUTO_TELEMETRY",
                "notes": note,
            },
            timeout=2,
        )
        return vis_resp.status_code == 201
    except requests.exceptions.RequestException:
        return False


def _flush_snapshot(analytics: ClinicZoneAnalytics, api_url: Optional[str]) -> dict:
    metrics = analytics.get_metrics()
    entries = int(metrics["total_footfall"])
    occupancy = int(metrics["current_occupancy"])
    append_vision_telemetry_row(
        entries=entries,
        exits=max(0, entries - occupancy),
        occupancy=occupancy,
        dwell_sec=float(metrics["avg_wait_seconds"]),
    )
    sync_telemetry_to_api(api_url, metrics)
    return metrics


def _open_capture(source: str):
    if source != "0" and os.path.exists(source):
        print(f"[INFO] Reading video stream: {source}")
        return cv2.VideoCapture(source)
    print("[INFO] Using live webcam feed...")
    return cv2.VideoCapture(0)


def _extract_detections(results):
    if results[0].boxes is not None and results[0].boxes.id is not None:
        return results[0].boxes.xyxy.cpu().numpy(), results[0].boxes.id.int().cpu().tolist()
    return [], []


def run_vision_pipeline(
    headless: bool = False,
    sync_interval_sec: float = 5.0,
    max_frames: Optional[int] = None,
    source: str = "data/synthetic_clinic.mp4",
    api_url: Optional[str] = None,
):
    print("--- Checklife Vision PoC: ROI & Dwell Time Engine ---")
    model = YOLO("yolov8n.pt")
    cap = _open_capture(source)
    success, first_frame = cap.read()
    if not success:
        print("[ERROR] Could not read video source.")
        return

    h, w, _ = first_frame.shape
    waiting_polygon = [
        (int(w * 0.15), int(h * 0.45)),
        (int(w * 0.85), int(h * 0.45)),
        (int(w * 0.90), int(h * 0.92)),
        (int(w * 0.10), int(h * 0.92)),
    ]
    analytics = ClinicZoneAnalytics(line_y=int(h * 0.40), waiting_zone_polygon=waiting_polygon)

    target_api = api_url or os.getenv("API_URL")
    last_sync = time.time()
    frame_idx = 0

    while cap.isOpened():
        if max_frames is not None and frame_idx >= max_frames:
            break
        success, frame = cap.read()
        if not success:
            break
        frame_idx += 1

        results = model.track(frame, persist=True, classes=[0], verbose=False)
        boxes, track_ids = _extract_detections(results)
        analytics.process_detections(boxes, track_ids)

        if time.time() - last_sync >= sync_interval_sec:
            _flush_snapshot(analytics, target_api)
            last_sync = time.time()

        if not headless:
            annotated_frame = analytics.draw_overlays(frame, boxes, track_ids)
            cv2.imshow("Meditrack ROI & Wait-Time Engine", annotated_frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    cap.release()
    if not headless:
        cv2.destroyAllWindows()

    final_metrics = _flush_snapshot(analytics, target_api)
    hourly_summary = aggregate_vision_analytics()
    print("Final Session Metrics:", final_metrics)
    print("Peak Congestion Summary:", hourly_summary["overall_metrics"])


def _parse_args():
    parser = argparse.ArgumentParser(description="Meditrack YOLOv8 Waiting Room Telemetry Engine")
    parser.add_argument("--headless", action="store_true", help="Run without GUI imshow window")
    parser.add_argument("--sync-interval", type=float, default=5.0, help="Seconds between CSV/API telemetry syncs")
    parser.add_argument("--max-frames", type=int, default=None, help="Optional frame limit before exiting")
    parser.add_argument("--source", type=str, default="data/synthetic_clinic.mp4", help="Video file or '0' for webcam")
    parser.add_argument("--api-url", type=str, default=None, help="Clinic Ops API base URL")
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    run_vision_pipeline(
        headless=args.headless,
        sync_interval_sec=args.sync_interval,
        max_frames=args.max_frames,
        source=args.source,
        api_url=args.api_url,
    )
