#!/usr/bin/env python3
"""Generate a 100% synthetic, zero-real-data forensic test pack for VIYUGAM AI.

Creates:
  - 4 short synthetic street/corridor MP4 clips with burned "[SYNTHETIC DEMO]" watermark
    and injected +862.0 s DVR clock drift on uncalibrated shop/street DVRs.
  - 1 synthetic suspect reference portrait (suspect_ref.png).
  - 1 Tamil + 1 English investigative query (queries.json).
  - Matching offline anpr_captures.csv and fastag_toll_logs.csv (5.9 km toll corridor leg)
    for getaway plate TN 45 BX 7821 + 6 uninvolved background vehicles for NTP-less drift calibration.
  - case_manifest.json with camera coordinates and synthetic ground-truth metadata.
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np

# Synthetic corridor coordinates (Trichy bypass synthetic scenario, zero real incidents)
CAMERAS = [
    {
        "camera_id": "CAM-01",
        "camera_label": "Chatram Market Shop DVR-01",
        "filename": "cam01_market_dvr.mp4",
        "latitude": 10.8286,
        "longitude": 78.6938,
        "true_start_utc": datetime(2026, 11, 25, 14, 10, 0, tzinfo=timezone.utc),
        "injected_drift_sec": 862.0,  # DVR clock runs +862.0 s fast
        "has_suspect": True,
        "has_handoff": False,
        "duration_sec": 8,
    },
    {
        "camera_id": "CAM-02",
        "camera_label": "Thillai Nagar Junction DVR-02",
        "filename": "cam02_junction_dvr.mp4",
        "latitude": 10.8241,
        "longitude": 78.6852,
        "true_start_utc": datetime(2026, 11, 25, 14, 15, 0, tzinfo=timezone.utc),
        "injected_drift_sec": 862.0,  # DVR clock runs +862.0 s fast
        "has_suspect": True,
        "has_handoff": True,
        "duration_sec": 10,
    },
    {
        "camera_id": "CAM-03",
        "camera_label": "NH-38 Bypass Entry Cam-03",
        "filename": "cam03_bypass_entry.mp4",
        "latitude": 10.8415,
        "longitude": 78.7044,
        "true_start_utc": datetime(2026, 11, 25, 14, 21, 0, tzinfo=timezone.utc),
        "injected_drift_sec": -145.0,  # DVR clock runs -145.0 s slow
        "has_suspect": False,
        "has_handoff": False,
        "duration_sec": 8,
    },
    {
        "camera_id": "CAM-04",
        "camera_label": "Samayapuram Highway ANPR-04",
        "filename": "cam04_highway_anpr.mp4",
        "latitude": 10.8762,
        "longitude": 78.7321,
        "true_start_utc": datetime(2026, 11, 25, 14, 27, 0, tzinfo=timezone.utc),
        "injected_drift_sec": 0.0,  # UTC-synced highway ANPR
        "has_suspect": False,
        "has_handoff": False,
        "duration_sec": 8,
    },
]

GETAWAY_PLATE = "TN 45 BX 7821"
BACKGROUND_PLATES = [
    "TN 45 AB 1102",
    "TN 01 CD 4419",
    "TN 37 EF 9023",
    "TN 45 GH 3318",
    "TN 72 JK 6150",
    "TN 45 LM 2844",
]


def _draw_watermark_and_osd(
    frame: np.ndarray,
    camera_label: str,
    osd_time: datetime,
    frame_idx: int,
) -> None:
    """Burn synthetic demo watermark and simulated DVR OSD timestamp into frame."""
    h, w = frame.shape[:2]
    # Top translucent dark strip for DVR OSD
    cv2.rectangle(frame, (0, 0), (w, 34), (24, 28, 36), -1)
    osd_str = f"{camera_label} | OSD: {osd_time.strftime('%Y-%m-%d %H:%M:%S')} | F{frame_idx:04d}"
    cv2.putText(frame, osd_str, (12, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (235, 240, 245), 1, cv2.LINE_AA)

    # Prominent [SYNTHETIC DEMO] watermark bottom-right
    wm = "[SYNTHETIC DEMO]"
    cv2.rectangle(frame, (w - 205, h - 32), (w - 8, h - 6), (146, 64, 14), -1)
    cv2.putText(frame, wm, (w - 196, h - 13), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (254, 243, 199), 1, cv2.LINE_AA)


def _draw_street_background(w: int, h: int, seed: int) -> np.ndarray:
    """Render a clean neutral synthetic street/corridor scene."""
    rng = np.random.default_rng(seed)
    img = np.full((h, w, 3), (225, 229, 234), dtype=np.uint8)
    # Sky / building horizon
    cv2.rectangle(img, (0, 34), (w, int(h * 0.42)), (208, 216, 226), -1)
    # Sidewalk
    cv2.rectangle(img, (0, int(h * 0.42)), (w, int(h * 0.54)), (192, 198, 206), -1)
    # Road asphalt
    cv2.rectangle(img, (0, int(h * 0.54)), (w, h), (95, 102, 112), -1)
    # Dashed lane markings
    for x in range(20, w, 90):
        cv2.rectangle(img, (x, int(h * 0.76)), (x + 48, int(h * 0.78)), (228, 232, 236), -1)
    # Subtle sensor grain
    noise = rng.integers(-4, 5, size=img.shape, dtype=np.int16)
    img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    return img


def _draw_suspect_figure(frame: np.ndarray, cx: int, cy: int, scale: float = 1.0) -> tuple[int, int, int, int]:
    """Draw a synthetic suspect silhouette (navy jacket + amber bag + distinct face patch)."""
    head_r = int(14 * scale)
    torso_w = int(30 * scale)
    torso_h = int(48 * scale)
    leg_h = int(42 * scale)

    # Head (warm skin tone with eyes/brow features for synthetic face detector/embedding)
    head_center = (cx, cy - torso_h // 2 - head_r)
    cv2.circle(frame, head_center, head_r, (148, 178, 212), -1)
    cv2.circle(frame, (head_center[0] - int(5 * scale), head_center[1] - int(2 * scale)), max(2, int(2 * scale)), (35, 35, 45), -1)
    cv2.circle(frame, (head_center[0] + int(5 * scale), head_center[1] - int(2 * scale)), max(2, int(2 * scale)), (35, 35, 45), -1)
    cv2.line(
        frame,
        (head_center[0] - int(4 * scale), head_center[1] + int(5 * scale)),
        (head_center[0] + int(4 * scale), head_center[1] + int(5 * scale)),
        (60, 60, 80),
        max(1, int(2 * scale)),
    )

    # Navy jacket torso
    tx1, ty1 = cx - torso_w // 2, cy - torso_h // 2
    tx2, ty2 = cx + torso_w // 2, cy + torso_h // 2
    cv2.rectangle(frame, (tx1, ty1), (tx2, ty2), (115, 58, 24), -1)  # BGR navy
    # Amber shoulder bag
    cv2.rectangle(frame, (tx2 - int(6 * scale), ty1 + int(10 * scale)), (tx2 + int(10 * scale), ty2 - int(4 * scale)), (30, 155, 225), -1)

    # Trousers / legs
    cv2.rectangle(frame, (tx1 + 2, ty2), (cx - 2, ty2 + leg_h), (52, 56, 66), -1)
    cv2.rectangle(frame, (cx + 2, ty2), (tx2 - 2, ty2 + leg_h), (52, 56, 66), -1)

    return (tx1 - 6, head_center[1] - head_r - 4, tx2 + int(12 * scale), ty2 + leg_h + 4)


def _draw_vehicle(
    frame: np.ndarray,
    x: int,
    y: int,
    plate: str,
    body_color: tuple[int, int, int] = (238, 242, 246),
) -> tuple[int, int, int, int]:
    """Draw a synthetic vehicle with a readable Indian license plate."""
    vw, vh = 190, 82
    cv2.rectangle(frame, (x, y + 22), (x + vw, y + vh), body_color, -1)
    cv2.rectangle(frame, (x + 28, y), (x + vw - 34, y + 26), (175, 192, 210), -1)
    cv2.rectangle(frame, (x, y + 22), (x + vw, y + vh), (55, 62, 72), 2)
    # Wheels
    cv2.circle(frame, (x + 38, y + vh), 15, (32, 36, 42), -1)
    cv2.circle(frame, (x + vw - 38, y + vh), 15, (32, 36, 42), -1)
    # License plate
    px1, py1, px2, py2 = x + 36, y + 48, x + vw - 36, y + 70
    cv2.rectangle(frame, (px1, py1), (px2, py2), (250, 250, 250), -1)
    cv2.rectangle(frame, (px1, py1), (px2, py2), (30, 30, 30), 1)
    cv2.putText(frame, plate, (px1 + 6, py2 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (15, 15, 20), 1, cv2.LINE_AA)
    return (x, y, x + vw, y + vh + 15)


def generate_suspect_reference(output_path: Path) -> None:
    """Generate a clean synthetic reference portrait matching the synthetic suspect."""
    img = np.full((256, 256, 3), (236, 240, 244), dtype=np.uint8)
    _draw_suspect_figure(img, 128, 155, scale=2.1)
    cv2.rectangle(img, (0, 224), (256, 256), (146, 64, 14), -1)
    cv2.putText(img, "[SYNTHETIC DEMO REF]", (26, 245), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (254, 243, 199), 1, cv2.LINE_AA)
    cv2.imwrite(str(output_path), img)


def generate_synthetic_case(output_dir: Path) -> dict:
    """Build the complete synthetic forensic test pack on disk."""
    output_dir.mkdir(parents=True, exist_ok=True)
    clips_dir = output_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    fps = 5.0
    width, height = 640, 360

    # 1. Suspect reference photo
    ref_path = output_dir / "suspect_ref.png"
    generate_suspect_reference(ref_path)

    # 2. Bilingual investigative queries
    queries = {
        "tamil": "நீல நிற சட்டை மற்றும் மஞ்சள் பை அணிந்த நபர் TN 45 BX 7821 வெள்ளை காரில் தப்பிச் சென்றார்",
        "english": "Suspect wearing navy jacket and amber bag boarded white car TN 45 BX 7821",
        "is_synthetic_demo": True,
    }
    (output_dir / "queries.json").write_text(json.dumps(queries, indent=2, ensure_ascii=False), encoding="utf-8")

    # 3. Generate 4 synthetic MP4 clips
    manifest_clips = []
    for idx, cam in enumerate(CAMERAS):
        clip_path = clips_dir / cam["filename"]
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(clip_path), fourcc, fps, (width, height))
        total_frames = int(cam["duration_sec"] * fps)
        base_bg = _draw_street_background(width, height, seed=100 + idx)

        for f in range(total_frames):
            frame = base_bg.copy()
            t_sec = f / fps
            osd_dt = cam["true_start_utc"] + timedelta(seconds=cam["injected_drift_sec"] + t_sec)

            if cam["camera_id"] == "CAM-01":
                # Suspect walks across market sidewalk
                sx = int(90 + (t_sec / cam["duration_sec"]) * 420)
                _draw_suspect_figure(frame, sx, 200, scale=1.0)
                # Background vehicle passing
                vx = int(460 - (t_sec / cam["duration_sec"]) * 380)
                _draw_vehicle(frame, vx, 225, BACKGROUND_PLATES[0], (185, 195, 208))

            elif cam["camera_id"] == "CAM-02":
                # Person-to-Vehicle handoff: suspect approaches parked getaway car TN 45 BX 7821,
                # boards at t=4.0s, car departs at t=5.0s
                if t_sec < 4.2:
                    sx = int(120 + (t_sec / 4.2) * 195)
                    _draw_suspect_figure(frame, sx, 210, scale=1.0)
                    _draw_vehicle(frame, 300, 215, GETAWAY_PLATE, (242, 245, 248))
                else:
                    vx = int(300 + ((t_sec - 4.2) / (cam["duration_sec"] - 4.2)) * 280)
                    _draw_vehicle(frame, min(vx, width - 195), 215, GETAWAY_PLATE, (242, 245, 248))

            elif cam["camera_id"] == "CAM-03":
                # Getaway car passes NH-38 bypass
                vx = int(40 + (t_sec / cam["duration_sec"]) * 400)
                _draw_vehicle(frame, vx, 220, GETAWAY_PLATE, (242, 245, 248))

            elif cam["camera_id"] == "CAM-04":
                # Getaway car passes Samayapuram Highway ANPR
                vx = int(60 + (t_sec / cam["duration_sec"]) * 380)
                _draw_vehicle(frame, vx, 220, GETAWAY_PLATE, (242, 245, 248))

            _draw_watermark_and_osd(frame, cam["camera_label"], osd_dt, f)
            writer.write(frame)

        writer.release()

        raw_osd_start = (
            cam["true_start_utc"] + timedelta(seconds=cam["injected_drift_sec"])
        ).strftime("%Y-%m-%dT%H:%M:%SZ")

        manifest_clips.append(
            {
                "camera_id": cam["camera_id"],
                "camera_label": cam["camera_label"],
                "file_path": str(clip_path),
                "file_name": cam["filename"],
                "latitude": cam["latitude"],
                "longitude": cam["longitude"],
                "raw_osd_start_utc": raw_osd_start,
                "true_start_utc": cam["true_start_utc"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                "injected_drift_sec": cam["injected_drift_sec"],
                "duration_sec": cam["duration_sec"],
                "fps": fps,
            }
        )

    # 4. Generate offline ANPR captures CSV (includes background vehicles + getaway car)
    # Note: DVR cameras record raw_osd_utc = true_utc + drift_sec; Highway ANPR records true UTC.
    anpr_path = output_dir / "anpr_captures.csv"
    anpr_rows = []
    base_t = datetime(2026, 11, 25, 14, 10, 0, tzinfo=timezone.utc)

    # 6 background vehicles seen across CAM-01, CAM-02, CAM-03, and UTC-anchored CAM-04
    # Travel time from CAM-01 -> CAM-04 is ~600s, CAM-02 -> CAM-04 is ~480s, CAM-03 -> CAM-04 is ~240s
    for i, plate in enumerate(BACKGROUND_PLATES):
        t0 = base_t + timedelta(seconds=45 * i)
        # Small realistic travel-time jitter (+/- 1.2s)
        jitter = (i % 3 - 1) * 0.6
        anpr_rows.append(
            {
                "capture_id": f"ANPR-BG-{i:02d}-C1",
                "camera_id": "CAM-01",
                "plate_number": plate,
                "raw_osd_utc": (t0 + timedelta(seconds=862.0 + jitter)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "is_utc_anchored": "0",
                "nominal_travel_to_anchor_sec": "600.0",
                "confidence": "0.96",
            }
        )
        anpr_rows.append(
            {
                "capture_id": f"ANPR-BG-{i:02d}-C2",
                "camera_id": "CAM-02",
                "plate_number": plate,
                "raw_osd_utc": (t0 + timedelta(seconds=120.0 + 862.0 - jitter)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "is_utc_anchored": "0",
                "nominal_travel_to_anchor_sec": "480.0",
                "confidence": "0.95",
            }
        )
        anpr_rows.append(
            {
                "capture_id": f"ANPR-BG-{i:02d}-C3",
                "camera_id": "CAM-03",
                "plate_number": plate,
                "raw_osd_utc": (t0 + timedelta(seconds=360.0 - 145.0 + jitter)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "is_utc_anchored": "0",
                "nominal_travel_to_anchor_sec": "240.0",
                "confidence": "0.94",
            }
        )
        anpr_rows.append(
            {
                "capture_id": f"ANPR-BG-{i:02d}-C4",
                "camera_id": "CAM-04",
                "plate_number": plate,
                "raw_osd_utc": (t0 + timedelta(seconds=600.0)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "is_utc_anchored": "1",
                "nominal_travel_to_anchor_sec": "0.0",
                "confidence": "0.98",
            }
        )

    # Add getaway vehicle ANPR hits
    anpr_rows.append(
        {
            "capture_id": "ANPR-SUSP-C2",
            "camera_id": "CAM-02",
            "plate_number": GETAWAY_PLATE,
            "raw_osd_utc": (datetime(2026, 11, 25, 14, 15, 5, tzinfo=timezone.utc) + timedelta(seconds=862.0)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "is_utc_anchored": "0",
            "nominal_travel_to_anchor_sec": "480.0",
            "confidence": "0.97",
        }
    )
    anpr_rows.append(
        {
            "capture_id": "ANPR-SUSP-C4",
            "camera_id": "CAM-04",
            "plate_number": GETAWAY_PLATE,
            "raw_osd_utc": datetime(2026, 11, 25, 14, 27, 4, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "is_utc_anchored": "1",
            "nominal_travel_to_anchor_sec": "0.0",
            "confidence": "0.98",
        }
    )

    with anpr_path.open("w", newline="", encoding="utf-8") as fh:
        writer_csv = csv.DictWriter(fh, fieldnames=list(anpr_rows[0].keys()))
        writer_csv.writeheader()
        writer_csv.writerows(anpr_rows)

    # 5. Generate offline FASTag toll corridor CSV (5.9 km highway leg)
    fastag_path = output_dir / "fastag_toll_logs.csv"
    fastag_rows = [
        {
            "txn_id": "FT-20261125-001",
            "plaza_id": "PLAZA-NH38-SAMAYAPURAM",
            "plaza_name": "Samayapuram Toll Plaza (NH-38)",
            "plate_number": GETAWAY_PLATE,
            "timestamp_utc": "2026-11-25T14:27:08Z",
            "lane_direction": "NORTHBOUND",
            "latitude": "10.8762",
            "longitude": "78.7321",
            "distance_from_prev_km": "0.0",
        },
        {
            "txn_id": "FT-20261125-002",
            "plaza_id": "PLAZA-NH38-THUVAKUDI",
            "plaza_name": "Padalur Corridor Plaza (NH-38)",
            "plate_number": GETAWAY_PLATE,
            "timestamp_utc": "2026-11-25T14:32:12Z",
            "lane_direction": "NORTHBOUND",
            "latitude": "10.9278",
            "longitude": "78.7455",
            "distance_from_prev_km": "5.9",
        },
    ]
    with fastag_path.open("w", newline="", encoding="utf-8") as fh:
        writer_csv = csv.DictWriter(fh, fieldnames=list(fastag_rows[0].keys()))
        writer_csv.writeheader()
        writer_csv.writerows(fastag_rows)

    # 6. Case manifest
    manifest = {
        "fir_number": "FIR-2026-TR-0891",
        "police_station": "Thillai Nagar Police Station (Synthetic)",
        "district": "Tiruchirappalli",
        "investigating_officer": "Insp. Karthikeyan S.",
        "badge_id": "TN-IO-4421",
        "is_synthetic_demo": True,
        "synthetic_notice": "[SYNTHETIC DEMO] Zero real police or citizen surveillance data.",
        "suspect_photo_path": str(ref_path),
        "queries_path": str(output_dir / "queries.json"),
        "anpr_csv_path": str(anpr_path),
        "fastag_csv_path": str(fastag_path),
        "getaway_plate": GETAWAY_PLATE,
        "clips": manifest_clips,
    }
    (output_dir / "case_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate VIYUGAM AI synthetic forensic test pack.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "data" / "synthetic_case",
        help="Destination directory for synthetic test pack.",
    )
    args = parser.parse_args()
    manifest = generate_synthetic_case(args.output_dir)
    print(f"[SYNTHETIC DEMO] Generated pack at {args.output_dir}")
    print(f"  FIR: {manifest['fir_number']}")
    print(f"  Clips: {len(manifest['clips'])} | Plate: {manifest['getaway_plate']}")
    print(f"  Manifest: {args.output_dir / 'case_manifest.json'}")


if __name__ == "__main__":
    main()
