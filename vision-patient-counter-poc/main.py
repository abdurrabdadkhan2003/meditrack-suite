import argparse
from datetime import datetime
import os
import time
from typing import Optional

import cv2
import requests
from ultralytics import YOLO

from analytics_aggregator import (
    MODULE_DIR,
    aggregate_vision_analytics,
    append_vision_telemetry_row,
)
from zone_analytics import ClinicZoneAnalytics

DEFAULT_MODEL_PATH = os.path.join(MODULE_DIR, "yolov8n.pt")
DEFAULT_SOURCE_PATH = os.path.join(MODULE_DIR, "data", "synthetic_clinic.mp4")


class VisionAPISession:
    """Caches JWT Bearer tokens across sync cycles and re-authenticates only on expiry."""

    def __init__(self, api_url: Optional[str], patient_id: int = 1):
        self.api_url = api_url.rstrip("/") if api_url else None
        self.patient_id = patient_id
        self.username = os.getenv("VISION_API_USER", "admin_user")
        self.password = os.getenv("VISION_API_PASSWORD", "admin123")
        self._token: Optional[str] = None

    def _authenticate(self) -> Optional[str]:
        if not self.api_url:
            return None
        try:
            resp = requests.post(
                f"{self.api_url}/login",
                data={"username": self.username, "password": self.password},
                timeout=3,
            )
            if resp.status_code == 200:
                self._token = resp.json().get("access_token")
                return self._token
        except requests.exceptions.RequestException:
            pass
        return None

    def push_metrics(self, metrics: dict) -> bool:
        if not self.api_url:
            return False
        token = self._token or self._authenticate()
        if not token:
            return False

        entries = int(metrics["total_footfall"])
        occupancy = int(metrics["current_occupancy"])
        exits = max(int(metrics.get("total_exits", 0)), max(0, entries - occupancy))
        note = (
            f"Entries:{entries} | Exits:{exits} | "
            f"Occ:{occupancy} | AvgWait:{metrics['avg_wait_seconds']}s"
        )
        payload = {
            "patient_id": self.patient_id,
            "visit_date": datetime.now().isoformat(),
            "reason_for_visit": "VISION_AUTO_TELEMETRY",
            "notes": note,
        }
        try:
            vis_resp = requests.post(
                f"{self.api_url}/visits",
                headers={"Authorization": f"Bearer {token}"},
                json=payload,
                timeout=3,
            )
            if vis_resp.status_code == 401:
                token = self._authenticate()
                if not token:
                    return False
                vis_resp = requests.post(
                    f"{self.api_url}/visits",
                    headers={"Authorization": f"Bearer {token}"},
                    json=payload,
                    timeout=3,
                )
            return vis_resp.status_code == 201
        except requests.exceptions.RequestException:
            return False


def sync_telemetry_to_api(api_url: Optional[str], metrics: dict) -> bool:
    """Posts a live YOLOv8 telemetry snapshot to Clinic Ops API /visits endpoint."""
    return VisionAPISession(api_url).push_metrics(metrics)


def _flush_snapshot(
    analytics: ClinicZoneAnalytics,
    api_session: VisionAPISession,
) -> dict:
    metrics = analytics.get_metrics()
    entries = int(metrics["total_footfall"])
    occupancy = int(metrics["current_occupancy"])
    exits = max(int(metrics.get("total_exits", 0)), max(0, entries - occupancy))
    append_vision_telemetry_row(
        entries=entries,
        exits=exits,
        occupancy=occupancy,
        dwell_sec=float(metrics["avg_wait_seconds"]),
    )
    api_session.push_metrics(metrics)
    return metrics


def _resolve_source(source: str) -> str:
    if source == "0" or os.path.exists(source):
        return source
    rel = os.path.join(MODULE_DIR, source)
    return rel if os.path.exists(rel) else source


def _open_capture(source: str):
    resolved = _resolve_source(source)
    if resolved != "0" and os.path.exists(resolved):
        print(f"[INFO] Reading video stream: {resolved}")
        return cv2.VideoCapture(resolved)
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
    source: str = DEFAULT_SOURCE_PATH,
    api_url: Optional[str] = None,
):
    print("--- Checklife Vision PoC: ROI & Dwell Time Engine ---")
    model_path = DEFAULT_MODEL_PATH if os.path.exists(DEFAULT_MODEL_PATH) else "yolov8n.pt"
    model = YOLO(model_path)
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
    patient_id = int(os.getenv("VISION_PATIENT_ID", "1"))
    api_session = VisionAPISession(target_api, patient_id=patient_id)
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
            _flush_snapshot(analytics, api_session)
            last_sync = time.time()

        if not headless:
            annotated_frame = analytics.draw_overlays(frame, boxes, track_ids)
            cv2.imshow("Meditrack ROI & Wait-Time Engine", annotated_frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    cap.release()
    if not headless:
        cv2.destroyAllWindows()

    final_metrics = _flush_snapshot(analytics, api_session)
    hourly_summary = aggregate_vision_analytics()
    print("Final Session Metrics:", final_metrics)
    print("Peak Congestion Summary:", hourly_summary["overall_metrics"])


def _parse_args():
    parser = argparse.ArgumentParser(description="Meditrack YOLOv8 Waiting Room Telemetry Engine")
    parser.add_argument("--headless", action="store_true", help="Run without GUI imshow window")
    parser.add_argument("--sync-interval", type=float, default=5.0, help="Seconds between CSV/API telemetry syncs")
    parser.add_argument("--max-frames", type=int, default=None, help="Optional frame limit before exiting")
    parser.add_argument("--source", type=str, default=DEFAULT_SOURCE_PATH, help="Video file or '0' for webcam")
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
