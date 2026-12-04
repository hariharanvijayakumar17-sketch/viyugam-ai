"""Forensic tests for Stage 5 Handoff, <0.90 Mandatory Human Gate, Stage 7 GIS & Stage 8 Dossier."""

from __future__ import annotations

import json
from pathlib import Path

from backend.db.repository import ForensicRepository
from backend.pipeline.stage5_handoff import is_valid_indian_plate, normalize_plate
from backend.services.orchestrator import run_full_pipeline
from scripts.generate_synthetic_case import generate_synthetic_case


def test_indian_plate_regex_validation() -> None:
    assert is_valid_indian_plate("TN 45 BX 7821") is True
    assert is_valid_indian_plate("TN45BX7821") is True
    assert normalize_plate("tn45bx7821") == "TN 45 BX 7821"
    assert is_valid_indian_plate("INVALID-123") is False


def test_mandatory_human_gate_auto_holds_below_090(tmp_path: Path) -> None:
    """Any candidate lead with fused_confidence < 0.90 MUST auto-hold for manual officer review."""
    repo = ForensicRepository(tmp_path / "gate.db")
    case = repo.create_case(
        fir_number="FIR-2026-GATE-01",
        police_station="Synthetic PS",
        investigating_officer="Insp. Test",
        badge_id="TN-IO-9999",
        is_synthetic_demo=True,
    )
    clip_id = repo.insert_media_clip(
        {
            "case_id": case["case_id"],
            "camera_id": "CAM-01",
            "file_path": "/tmp/fake.mp4",
            "file_name": "fake.mp4",
            "file_size_bytes": 100,
            "sha256_digest": "a" * 64,
            "raw_osd_start_utc": "2026-11-25T14:10:00Z",
        }
    )

    low_lead_id = repo.insert_candidate_lead(
        {
            "case_id": case["case_id"],
            "clip_id": clip_id,
            "camera_id": "CAM-01",
            "tracklet_id": "trk-low",
            "lead_type": "person_sighting",
            "frame_index": 1,
            "frame_image_path": "/tmp/f1.jpg",
            "fused_confidence": 0.84,
            "raw_osd_utc": "2026-11-25T14:10:00Z",
            "calibrated_ist": "2026-11-25 19:40:00 IST",
            "clip_sha256": "a" * 64,
        }
    )
    high_lead_id = repo.insert_candidate_lead(
        {
            "case_id": case["case_id"],
            "clip_id": clip_id,
            "camera_id": "CAM-01",
            "tracklet_id": "trk-high",
            "lead_type": "person_sighting",
            "frame_index": 2,
            "frame_image_path": "/tmp/f2.jpg",
            "fused_confidence": 0.95,
            "raw_osd_utc": "2026-11-25T14:10:02Z",
            "calibrated_ist": "2026-11-25 19:40:02 IST",
            "clip_sha256": "a" * 64,
        }
    )

    leads = {l["lead_id"]: l for l in repo.list_candidate_leads(case["case_id"])}
    assert leads[low_lead_id]["requires_manual_review"] == 1
    assert leads[low_lead_id]["adjudication_status"] == "HOLD"
    assert leads[high_lead_id]["requires_manual_review"] == 0
    assert leads[high_lead_id]["adjudication_status"] == "PENDING"


def test_full_8_stage_pipeline_person_vehicle_fastag_and_dossier(tmp_path: Path) -> None:
    """Run all 8 stages end-to-end on the synthetic pack and verify handoff, toll link, GIS & PDF."""
    pack_dir = tmp_path / "synthetic_pack"
    manifest = generate_synthetic_case(pack_dir)
    repo = ForensicRepository(tmp_path / "full.db")

    queries = json.loads(Path(manifest["queries_path"]).read_text(encoding="utf-8"))
    case = repo.create_case(
        fir_number=manifest["fir_number"],
        police_station=manifest["police_station"],
        investigating_officer=manifest["investigating_officer"],
        badge_id=manifest["badge_id"],
        suspect_photo_path=manifest["suspect_photo_path"],
        query_text_raw=queries["tamil"],
        is_synthetic_demo=True,
    )

    summary = run_full_pipeline(
        repo=repo,
        case_id=case["case_id"],
        clip_specs=manifest["clips"],
        suspect_photo_path=manifest["suspect_photo_path"],
        query_text_raw=queries["tamil"],
        anpr_csv_path=manifest["anpr_csv_path"],
        fastag_csv_path=manifest["fastag_csv_path"],
        badge_id=manifest["badge_id"],
    )

    assert summary["lead_count"] >= 2
    assert summary["handoff_count"] >= 1
    assert Path(summary["dossier_pdf"]).exists()
    assert Path(summary["dossier_json"]).exists()

    handoffs = repo.list_handoff_links(case["case_id"])
    linked = [h for h in handoffs if h["plate_text"] == "TN 45 BX 7821"]
    assert len(linked) >= 1
    assert linked[0]["plate_regex_valid"] == 1
    assert linked[0]["corridor_distance_km"] == 5.9

    valid_chain, count = repo.verify_audit_chain(case["case_id"])
    assert valid_chain is True
    assert count >= 3
