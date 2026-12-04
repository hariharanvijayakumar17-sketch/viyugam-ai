"""Stage 6 — Bit-Preserving NTP-Less DVR Clock Calibration via RANSAC + Huber Least Squares."""

from __future__ import annotations

import csv
import hashlib
import hmac
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import least_squares

from backend.config import settings
from backend.db.repository import ForensicRepository, utc_now_iso
from backend.pipeline.stage5_handoff import normalize_plate


def _parse_utc(ts: str) -> float:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()


def solve_camera_offset_ransac_huber(
    raw_observations: list[float],
    inlier_threshold_sec: float = 5.0,
) -> tuple[float, float, int]:
    """Solve scalar camera clock offset delta_c robustly using RANSAC + Huber least squares.

    Each observation is an implied offset:
        y_i = t_raw_osd(cam_c) - (t_utc_anchor - nominal_travel_sec)
    Returns (offset_sec, residual_mae_sec, inlier_count).
    """
    if not raw_observations:
        return 0.0, 0.0, 0

    arr = np.asarray(raw_observations, dtype=np.float64)
    if arr.size == 1:
        return round(float(arr[0]), 3), 0.0, 1

    # Step 1: 1D RANSAC consensus to reject gross outliers (e.g., wrong plate matches or parked cars)
    best_inliers = np.ones(arr.shape, dtype=bool)
    best_count = 0
    for candidate in arr:
        inliers = np.abs(arr - candidate) <= inlier_threshold_sec
        count = int(np.count_nonzero(inliers))
        if count > best_count:
            best_count = count
            best_inliers = inliers

    inlier_vals = arr[best_inliers] if best_count >= 2 else arr

    # Step 2: Huber robust least squares refinement on consensus inliers
    init_guess = np.array([float(np.median(inlier_vals))], dtype=np.float64)
    res = least_squares(
        lambda x: inlier_vals - x[0],
        x0=init_guess,
        loss="huber",
        f_scale=1.5,
    )
    offset_sec = round(float(res.x[0]), 3)
    mae_sec = round(float(np.mean(np.abs(inlier_vals - offset_sec))), 3)
    return offset_sec, mae_sec, int(inlier_vals.size)


def run_stage6_drift_fix(
    repo: ForensicRepository,
    case_id: str,
    anpr_csv_path: Path | str,
    badge_id: str = "SYSTEM",
    role: str = "officer",
    fir_number: str = "",
) -> dict[str, Any]:
    """Calibrate uncalibrated DVR cameras against UTC-anchored ANPR/FASTag plazas.

    Writes a signed JSON sidecar manifest; NEVER modifies raw video bytes.
    """
    path = Path(anpr_csv_path)
    if not path.exists():
        raise FileNotFoundError(f"ANPR calibration CSV not found: {path}")

    with path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    # Separate UTC-anchored observations from uncalibrated DVR observations
    anchors_by_plate: dict[str, list[dict[str, Any]]] = {}
    uncalibrated_by_cam: dict[str, list[dict[str, Any]]] = {}

    for r in rows:
        plate = normalize_plate(r.get("plate_number", ""))
        if not plate:
            continue
        r["_plate_norm"] = plate
        r["_ts_epoch"] = _parse_utc(r["raw_osd_utc"])
        if str(r.get("is_utc_anchored", "0")).strip() == "1":
            anchors_by_plate.setdefault(plate, []).append(r)
        else:
            uncalibrated_by_cam.setdefault(r["camera_id"], []).append(r)

    camera_results: list[dict[str, Any]] = []
    sidecar_dir = settings.data_dir / "cases" / case_id
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    sidecar_path = sidecar_dir / "clock_calibration_sidecar.json"

    for cam_id, obs_list in sorted(uncalibrated_by_cam.items()):
        implied_offsets: list[float] = []
        evidence_pairs: list[dict[str, Any]] = []

        for obs in obs_list:
            plate = obs["_plate_norm"]
            anchor_hits = anchors_by_plate.get(plate, [])
            if not anchor_hits:
                continue
            anchor = anchor_hits[0]
            nominal_travel = float(obs.get("nominal_travel_to_anchor_sec", 0.0) or 0.0)
            expected_true_epoch = anchor["_ts_epoch"] - nominal_travel
            implied_delta = obs["_ts_epoch"] - expected_true_epoch
            implied_offsets.append(implied_delta)
            evidence_pairs.append(
                {
                    "plate_number": plate,
                    "camera_id": cam_id,
                    "anchor_camera_id": anchor["camera_id"],
                    "raw_osd_utc": obs["raw_osd_utc"],
                    "anchor_utc": anchor["raw_osd_utc"],
                    "nominal_travel_sec": nominal_travel,
                    "implied_offset_sec": round(implied_delta, 3),
                }
            )

        offset_sec, mae_sec, inlier_count = solve_camera_offset_ransac_huber(implied_offsets)
        camera_results.append(
            {
                "camera_id": cam_id,
                "offset_sec": offset_sec,
                "residual_mae_sec": mae_sec,
                "inlier_count": inlier_count,
                "solver_method": "RANSAC-HUBER",
                "evidence_pairs": evidence_pairs,
            }
        )

    # Also record UTC-anchored cameras with 0.0s offset
    anchor_cams = sorted({r["camera_id"] for hits in anchors_by_plate.values() for r in hits})
    for acam in anchor_cams:
        if not any(c["camera_id"] == acam for c in camera_results):
            camera_results.append(
                {
                    "camera_id": acam,
                    "offset_sec": 0.0,
                    "residual_mae_sec": 0.0,
                    "inlier_count": 0,
                    "solver_method": "UTC-ANCHOR",
                    "evidence_pairs": [],
                }
            )

    # Build signed JSON sidecar manifest (bit-preserving: raw video bytes untouched)
    sidecar_payload = {
        "case_id": case_id,
        "generated_at_utc": utc_now_iso(),
        "bit_preserving": True,
        "raw_video_modified": False,
        "cameras": camera_results,
    }
    canonical_bytes = json.dumps(sidecar_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    signature = hmac.new(
        settings.session_secret.encode("utf-8"), canonical_bytes, hashlib.sha256
    ).hexdigest()
    sidecar_doc = {**sidecar_payload, "hmac_sha256_signature": signature}
    sidecar_text = json.dumps(sidecar_doc, indent=2)
    sidecar_path.write_text(sidecar_text, encoding="utf-8")
    sidecar_sha256 = hashlib.sha256(sidecar_text.encode("utf-8")).hexdigest()

    # Persist to SQLite
    for cam in camera_results:
        repo.insert_clock_offset(
            {
                "case_id": case_id,
                "camera_id": cam["camera_id"],
                "offset_sec": cam["offset_sec"],
                "residual_mae_sec": cam["residual_mae_sec"],
                "inlier_count": cam["inlier_count"],
                "solver_method": cam["solver_method"],
                "evidence_pairs": cam["evidence_pairs"],
                "sidecar_path": str(sidecar_path),
                "sidecar_sha256": sidecar_sha256,
            }
        )

    if fir_number:
        repo.append_audit_event(
            case_id=case_id,
            fir_number=fir_number,
            badge_id=badge_id,
            role=role,
            action="STAGE6_DRIFT_CALIBRATED",
            target_id=case_id,
            payload={
                "sidecar_sha256": sidecar_sha256,
                "offsets": {c["camera_id"]: c["offset_sec"] for c in camera_results},
            },
        )

    return {
        "sidecar_path": str(sidecar_path),
        "sidecar_sha256": sidecar_sha256,
        "cameras": camera_results,
    }
