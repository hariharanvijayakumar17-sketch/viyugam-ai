"""Forensic unit & integration tests for Stage 6 NTP-less DVR Clock Drift Solver."""

from __future__ import annotations

from pathlib import Path

from backend.db.repository import ForensicRepository
from backend.pipeline.stage1_ingest import compute_file_sha256
from backend.pipeline.stage6_drift_fix import (
    run_stage6_drift_fix,
    solve_camera_offset_ransac_huber,
)
from scripts.generate_synthetic_case import generate_synthetic_case


def test_ransac_huber_recovers_862s_with_outliers() -> None:
    """Verify RANSAC+Huber recovers +862.0 s within <2.0 s even with gross outliers."""
    observations = [861.4, 862.6, 862.0, 861.8, 862.2, 862.1, 1420.5, -310.0]
    offset_sec, mae_sec, inliers = solve_camera_offset_ransac_huber(observations)
    assert abs(offset_sec - 862.0) < 2.0
    assert inliers == 6
    assert mae_sec < 1.0


def test_stage6_synthetic_drift_recovery_and_bit_preservation(tmp_path: Path) -> None:
    """Verify +862.0 s synthetic offset recovery within <2.0 s and zero raw video mutation."""
    pack_dir = tmp_path / "synthetic_pack"
    manifest = generate_synthetic_case(pack_dir)
    repo = ForensicRepository(tmp_path / "ledger.db")

    # Record raw SHA-256 of every clip BEFORE Stage 6
    pre_hashes = {
        c["camera_id"]: compute_file_sha256(c["file_path"]) for c in manifest["clips"]
    }

    case = repo.create_case(
        fir_number=manifest["fir_number"],
        police_station=manifest["police_station"],
        investigating_officer=manifest["investigating_officer"],
        badge_id=manifest["badge_id"],
        is_synthetic_demo=True,
    )

    s6 = run_stage6_drift_fix(
        repo=repo,
        case_id=case["case_id"],
        anpr_csv_path=manifest["anpr_csv_path"],
        badge_id=manifest["badge_id"],
        fir_number=manifest["fir_number"],
    )

    offsets = {c["camera_id"]: c["offset_sec"] for c in s6["cameras"]}
    assert abs(offsets["CAM-01"] - 862.0) < 2.0
    assert abs(offsets["CAM-02"] - 862.0) < 2.0
    assert abs(offsets["CAM-03"] - (-145.0)) < 2.0
    assert offsets["CAM-04"] == 0.0
    assert Path(s6["sidecar_path"]).exists()
    assert len(s6["sidecar_sha256"]) == 64

    # Verify raw video bytes are 100% untouched
    for c in manifest["clips"]:
        assert compute_file_sha256(c["file_path"]) == pre_hashes[c["camera_id"]]
