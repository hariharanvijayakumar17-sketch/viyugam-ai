"""Background & synchronous 8-stage forensic pipeline orchestrator with live stage timings."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from backend.config import settings
from backend.db.repository import ForensicRepository
from backend.pipeline.stage1_ingest import run_stage1_ingest
from backend.pipeline.stage2_detect import run_stage2_detect
from backend.pipeline.stage3_track import run_stage3_track
from backend.pipeline.stage4_reid import run_stage4_reid
from backend.pipeline.stage5_handoff import run_stage5_handoff
from backend.pipeline.stage6_drift_fix import run_stage6_drift_fix
from backend.pipeline.stage7_gis import build_gis_trail, utc_to_calibrated_ist
from backend.pipeline.stage8_dossier import export_forensic_dossier

STAGE_DEFINITIONS = [
    (1, "Ingest & Merkle"),
    (2, "Detect"),
    (3, "ByteTrack"),
    (4, "Multimodal Re-ID"),
    (5, "Handoff & ANPR"),
    (6, "Drift-Fix"),
    (7, "GIS Plot"),
    (8, "Dossier"),
]

# In-memory stage progress tracker per case_id (for live UI polling / SSE)
_PIPELINE_STATE: dict[str, list[dict[str, Any]]] = {}


def get_pipeline_state(case_id: str) -> list[dict[str, Any]]:
    if case_id not in _PIPELINE_STATE:
        return [
            {"stage": num, "name": name, "status": "PENDING", "duration_ms": 0, "detail": ""}
            for num, name in STAGE_DEFINITIONS
        ]
    return _PIPELINE_STATE[case_id]


def _set_stage(case_id: str, stage_num: int, status: str, duration_ms: int = 0, detail: str = "") -> None:
    if case_id not in _PIPELINE_STATE:
        _PIPELINE_STATE[case_id] = [
            {"stage": num, "name": name, "status": "PENDING", "duration_ms": 0, "detail": ""}
            for num, name in STAGE_DEFINITIONS
        ]
    for item in _PIPELINE_STATE[case_id]:
        if item["stage"] == stage_num:
            item["status"] = status
            item["duration_ms"] = duration_ms
            item["detail"] = detail
            break


def run_full_pipeline(
    repo: ForensicRepository,
    case_id: str,
    clip_specs: list[dict[str, Any]],
    suspect_photo_path: str | Path,
    query_text_raw: str,
    anpr_csv_path: str | Path | None = None,
    fastag_csv_path: str | Path | None = None,
    badge_id: str = "SYSTEM",
    role: str = "officer",
) -> dict[str, Any]:
    """Execute all 8 forensic stages sequentially and persist all artifacts to SQLite."""
    case = repo.get_case(case_id)
    if not case:
        raise ValueError(f"Case not found: {case_id}")
    fir_number = case["fir_number"]
    repo.update_case_status(case_id, "RUNNING")

    # Stage 1: Ingest + SHA-256 + RFC 6962 Merkle
    _set_stage(case_id, 1, "RUNNING")
    t0 = time.perf_counter()
    s1 = run_stage1_ingest(repo, case_id, clip_specs, badge_id=badge_id, role=role, fir_number=fir_number)
    _set_stage(case_id, 1, "DONE", int((time.perf_counter() - t0) * 1000), f"{s1['clip_count']} clips locked")

    # Stage 2: Detect
    _set_stage(case_id, 2, "RUNNING")
    t0 = time.perf_counter()
    s2 = run_stage2_detect(s1["clips"], sample_fps=2.0)
    _set_stage(case_id, 2, "DONE", int((time.perf_counter() - t0) * 1000), f"{s2['total_detections']} boxes")

    # Stage 3: ByteTrack + Keyframe selector
    _set_stage(case_id, 3, "RUNNING")
    t0 = time.perf_counter()
    tracklets = run_stage3_track(repo, case_id, s2["per_clip_frames"])
    _set_stage(case_id, 3, "DONE", int((time.perf_counter() - t0) * 1000), f"{len(tracklets)} tracklets")

    # Stage 4: Multimodal Re-ID
    _set_stage(case_id, 4, "RUNNING")
    t0 = time.perf_counter()
    person_tracklets = [t for t in tracklets if t["object_class"] == "person"]
    s4 = run_stage4_reid(suspect_photo_path, query_text_raw, person_tracklets)
    _set_stage(case_id, 4, "DONE", int((time.perf_counter() - t0) * 1000), f"{len(s4['results'])} scored")

    # Stage 5: Handoff & ANPR + FASTag join
    _set_stage(case_id, 5, "RUNNING")
    t0 = time.perf_counter()
    s5 = run_stage5_handoff(
        repo,
        case_id,
        tracklets,
        anpr_csv_path=anpr_csv_path,
        fastag_csv_path=fastag_csv_path,
        query_text_en=s4["translation"]["translated_text"],
    )
    _set_stage(case_id, 5, "DONE", int((time.perf_counter() - t0) * 1000), f"{s5['handoff_count']} handoffs")

    # Stage 6: NTP-Less Drift-Fix
    _set_stage(case_id, 6, "RUNNING")
    t0 = time.perf_counter()
    offsets_map: dict[str, float] = {}
    s6: dict[str, Any] = {"cameras": []}
    if anpr_csv_path and Path(anpr_csv_path).exists():
        s6 = run_stage6_drift_fix(
            repo, case_id, anpr_csv_path, badge_id=badge_id, role=role, fir_number=fir_number
        )
        offsets_map = {c["camera_id"]: c["offset_sec"] for c in s6["cameras"]}
    _set_stage(case_id, 6, "DONE", int((time.perf_counter() - t0) * 1000), f"{len(offsets_map)} cameras synced")

    # Materialize Candidate Leads with Calibrated IST Timestamps & Mandatory <0.90 Human Gate
    clips_by_id = {c["clip_id"]: c for c in s1["clips"]}
    tracklets_by_id = {t["tracklet_id"]: t for t in tracklets}
    handoff_by_person = {h["person_tracklet_id"]: h for h in s5["links"]}

    for res in s4["results"]:
        trk = tracklets_by_id[res.tracklet_id]
        clip = clips_by_id[trk["clip_id"]]
        kf = res.best_keyframe
        offset_sec = offsets_map.get(clip["camera_id"], 0.0)
        cal_ist = utc_to_calibrated_ist(
            clip["raw_osd_start_utc"], offset_sec=offset_sec, add_sec=float(kf["timestamp_sec"])
        )
        hoff = handoff_by_person.get(res.tracklet_id)
        repo.insert_candidate_lead(
            {
                "case_id": case_id,
                "clip_id": clip["clip_id"],
                "camera_id": clip["camera_id"],
                "tracklet_id": trk["tracklet_id"],
                "lead_type": "vehicle_handoff" if hoff else "person_sighting",
                "frame_index": kf["frame_index"],
                "frame_image_path": kf["frame_image_path"],
                "bbox": kf["bbox"],
                "face_score": res.face_score,
                "body_score": res.body_score,
                "text_score": res.text_score,
                "handoff_score": hoff["handoff_confidence"] if hoff else 0.0,
                "fused_confidence": res.fused_confidence,
                "raw_osd_utc": clip["raw_osd_start_utc"],
                "calibrated_ist": cal_ist,
                "clock_offset_sec": offset_sec,
                "clip_sha256": clip["sha256_digest"],
                "plate_text": hoff["plate_text"] if hoff else None,
                "latitude": clip.get("latitude"),
                "longitude": clip.get("longitude"),
            }
        )

    # Stage 7: GIS Plot
    _set_stage(case_id, 7, "RUNNING")
    t0 = time.perf_counter()
    leads = repo.list_candidate_leads(case_id)
    gis = build_gis_trail(leads, s5["links"])
    _set_stage(case_id, 7, "DONE", int((time.perf_counter() - t0) * 1000), f"{gis['summary']['point_count']} pts")

    # Stage 8: Dossier Export
    _set_stage(case_id, 8, "RUNNING")
    t0 = time.perf_counter()
    dossier = export_forensic_dossier(repo, case_id, exported_by_badge=badge_id, exported_by_role=role)
    _set_stage(case_id, 8, "DONE", int((time.perf_counter() - t0) * 1000), "JSON + PDF ready")

    repo.update_case_status(case_id, "READY_FOR_REVIEW")
    return {
        "case_id": case_id,
        "merkle_root": s1["merkle_root"],
        "lead_count": len(leads),
        "handoff_count": s5["handoff_count"],
        "gis_summary": gis["summary"],
        "dossier_pdf": dossier["pdf_path"],
        "dossier_json": dossier["json_path"],
    }
