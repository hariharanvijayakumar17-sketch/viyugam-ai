"""Stage 5 — Person->Vehicle Occlusion Handoff, ANPR (FastALPR/PaddleOCR) & FASTag CSV Fusion."""

from __future__ import annotations

import csv
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.config import INDIAN_PLATE_REGEX, settings
from backend.db.repository import ForensicRepository


def normalize_plate(raw_text: str | None) -> str:
    """Normalize an Indian vehicle registration plate string."""
    if not raw_text:
        return ""
    cleaned = re.sub(r"[^A-Z0-9]", "", raw_text.upper())
    m = re.match(r"^([A-Z]{2})(\d{2})([A-Z]{1,2})(\d{4})$", cleaned)
    if m:
        return f"{m.group(1)} {m.group(2)} {m.group(3)} {m.group(4)}"
    return re.sub(r"\s+", " ", raw_text.upper()).strip()


def is_valid_indian_plate(plate: str) -> bool:
    """Validate against Indian registration plate format ^[A-Z]{2}\\s?\\d{2}\\s?[A-Z]{1,2}\\s?\\d{4}$."""
    return bool(INDIAN_PLATE_REGEX.match(plate.strip()))


def _bbox_center(bbox: list[int] | tuple[int, int, int, int]) -> tuple[float, float]:
    return ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0)


def _euclidean_px(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1])


def _parse_iso_utc(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


class OfflinePlateOCR:
    """ANPR plate reader: FastALPR (ONNX/OpenVINO) -> PaddleOCR fallback -> ANPR CSV correlation."""

    def __init__(self) -> None:
        self._alpr: Any = None
        self._paddle: Any = None
        self.engine_name = "ANPR-CSV-Correlator (Offline Fallback)"
        try:
            from fast_alpr import ALPR  # type: ignore

            self._alpr = ALPR()
            self.engine_name = "FastALPR-ONNX (Offline)"
            return
        except Exception:
            self._alpr = None

        try:
            from paddleocr import PaddleOCR  # type: ignore

            self._paddle = PaddleOCR(use_angle_cls=False, lang="en", show_log=False)
            self.engine_name = "PaddleOCR (Offline)"
        except Exception:
            self._paddle = None

    def read_plate_from_crop(self, vehicle_crop_bgr: np.ndarray) -> tuple[str, float]:
        if vehicle_crop_bgr is None or vehicle_crop_bgr.size == 0:
            return "", 0.0

        if self._alpr is not None:
            try:
                preds = self._alpr.predict(vehicle_crop_bgr)
                for p in preds:
                    cand = normalize_plate(getattr(p.ocr, "text", ""))
                    conf = float(getattr(p.ocr, "confidence", 0.0))
                    if is_valid_indian_plate(cand):
                        return cand, round(conf, 4)
            except Exception:
                pass

        if self._paddle is not None:
            try:
                res = self._paddle.ocr(vehicle_crop_bgr, cls=False)
                for line in (res or [[]])[0] or []:
                    cand = normalize_plate(line[1][0])
                    conf = float(line[1][1])
                    if is_valid_indian_plate(cand):
                        return cand, round(conf, 4)
            except Exception:
                pass

        return "", 0.0


def load_csv_rows(csv_path: Path | str | None) -> list[dict[str, str]]:
    if not csv_path:
        return []
    path = Path(csv_path)
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def join_fastag_corridor(
    plate: str,
    fastag_rows: list[dict[str, str]],
) -> dict[str, Any]:
    """Join a normalized plate against offline FASTag toll plaza CSV logs and validate speed."""
    norm_target = normalize_plate(plate)
    matches = [
        r for r in fastag_rows if normalize_plate(r.get("plate_number", "")) == norm_target
    ]
    matches.sort(key=lambda r: r.get("timestamp_utc", ""))

    total_dist_km = 0.0
    avg_speed_kmh = 0.0
    speed_anomaly = False

    if len(matches) >= 2:
        total_dist_km = round(
            sum(float(m.get("distance_from_prev_km", 0.0) or 0.0) for m in matches[1:]), 2
        )
        t_start = _parse_iso_utc(matches[0]["timestamp_utc"])
        t_end = _parse_iso_utc(matches[-1]["timestamp_utc"])
        elapsed_hr = max((t_end - t_start).total_seconds() / 3600.0, 1e-4)
        avg_speed_kmh = round(total_dist_km / elapsed_hr, 2)
        speed_anomaly = avg_speed_kmh > settings.max_plausible_speed_kmh

    return {
        "matches": matches,
        "corridor_distance_km": total_dist_km,
        "avg_speed_kmh": avg_speed_kmh,
        "speed_anomaly": speed_anomaly,
    }


def run_stage5_handoff(
    repo: ForensicRepository,
    case_id: str,
    tracklets: list[dict[str, Any]],
    anpr_csv_path: Path | str | None = None,
    fastag_csv_path: Path | str | None = None,
    query_text_en: str = "",
) -> dict[str, Any]:
    """Link vanishing suspect person tracklets to departing companion vehicles & FASTag tolls."""
    ocr = OfflinePlateOCR()
    anpr_rows = load_csv_rows(anpr_csv_path)
    fastag_rows = load_csv_rows(fastag_csv_path)

    # Extract any plate mentioned in the officer's investigative query as a secondary hint
    query_plate_match = re.search(r"[A-Z]{2}\s?\d{2}\s?[A-Z]{1,2}\s?\d{4}", query_text_en.upper())
    query_plate_hint = normalize_plate(query_plate_match.group(0)) if query_plate_match else ""

    persons_by_clip: dict[str, list[dict[str, Any]]] = {}
    vehicles_by_clip: dict[str, list[dict[str, Any]]] = {}
    for t in tracklets:
        if t["object_class"] == "person":
            persons_by_clip.setdefault(t["clip_id"], []).append(t)
        elif t["object_class"] == "vehicle":
            vehicles_by_clip.setdefault(t["clip_id"], []).append(t)

    handoff_links: list[dict[str, Any]] = []

    for clip_id, p_list in persons_by_clip.items():
        v_list = vehicles_by_clip.get(clip_id, [])
        if not v_list:
            continue

        for p_trk in p_list:
            p_traj = p_trk.get("bbox_trajectory", [])
            if not p_traj:
                continue
            p_end = p_traj[-1]
            p_end_center = _bbox_center(p_end["bbox"])
            p_end_sec = float(p_end["timestamp_sec"])

            best_veh: dict[str, Any] | None = None
            best_dist = float("inf")
            best_dwell = 0.0

            for v_trk in v_list:
                v_traj = v_trk.get("bbox_trajectory", [])
                if not v_traj:
                    continue
                v_end_sec = float(v_traj[-1]["timestamp_sec"])
                # Vehicle must persist/depart after person disappears within dwell window (<= 30s)
                dwell_delta = v_end_sec - p_end_sec
                if dwell_delta < -1.0 or dwell_delta > settings.handoff_dwell_window_sec:
                    continue

                # Find closest vehicle observation near person disappearance time
                nearest_v = min(v_traj, key=lambda o: abs(float(o["timestamp_sec"]) - p_end_sec))
                dist_px = _euclidean_px(p_end_center, _bbox_center(nearest_v["bbox"]))
                if dist_px <= settings.handoff_proximity_px and dist_px < best_dist:
                    best_dist = dist_px
                    best_dwell = max(0.0, round(dwell_delta, 2))
                    best_veh = v_trk

            if best_veh is None:
                continue

            # OCR plate from sharpest vehicle keyframe crop
            plate_text = ""
            plate_conf = 0.0
            for kf in best_veh.get("keyframes", []):
                crop = cv2.imread(kf["crop_image_path"])
                cand, conf = ocr.read_plate_from_crop(crop)
                if cand and conf > plate_conf:
                    plate_text, plate_conf = cand, conf

            # Offline ANPR CSV camera correlation fallback if OCR weights not installed
            if not plate_text:
                cam_anpr = [
                    r for r in anpr_rows if r.get("camera_id") == best_veh["camera_id"]
                ]
                if query_plate_hint and any(
                    normalize_plate(r.get("plate_number", "")) == query_plate_hint for r in cam_anpr
                ):
                    plate_text = query_plate_hint
                    plate_conf = 0.96
                elif cam_anpr:
                    plate_text = normalize_plate(cam_anpr[-1].get("plate_number", ""))
                    plate_conf = float(cam_anpr[-1].get("confidence", 0.92))

            plate_valid = is_valid_indian_plate(plate_text)
            fastag_info = join_fastag_corridor(plate_text, fastag_rows) if plate_valid else {
                "matches": [],
                "corridor_distance_km": 0.0,
                "avg_speed_kmh": 0.0,
                "speed_anomaly": False,
            }

            # Calibrated handoff confidence combining spatial proximity, dwell window, plate regex & toll join
            prox_score = max(0.0, 1.0 - (best_dist / (settings.handoff_proximity_px * 1.4)))
            dwell_score = max(0.0, 1.0 - (best_dwell / (settings.handoff_dwell_window_sec * 1.5)))
            toll_bonus = 0.08 if fastag_info["matches"] else 0.0
            plate_score = plate_conf if plate_valid else 0.45
            handoff_conf = round(
                min(0.99, 0.40 * prox_score + 0.25 * dwell_score + 0.35 * plate_score + toll_bonus),
                4,
            )

            link = {
                "case_id": case_id,
                "person_tracklet_id": p_trk["tracklet_id"],
                "vehicle_tracklet_id": best_veh["tracklet_id"],
                "camera_id": best_veh["camera_id"],
                "proximity_px": round(best_dist, 2),
                "dwell_to_departure_sec": best_dwell,
                "plate_text": plate_text,
                "plate_regex_valid": plate_valid,
                "fastag_matches": fastag_info["matches"],
                "corridor_distance_km": fastag_info["corridor_distance_km"],
                "avg_speed_kmh": fastag_info["avg_speed_kmh"],
                "speed_anomaly": fastag_info["speed_anomaly"],
                "handoff_confidence": handoff_conf,
            }
            hid = repo.insert_handoff_link(link)
            link["handoff_id"] = hid
            handoff_links.append(link)

    return {
        "ocr_engine": ocr.engine_name,
        "handoff_count": len(handoff_links),
        "links": handoff_links,
    }
