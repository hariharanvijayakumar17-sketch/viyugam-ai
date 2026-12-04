"""Forensic unit & integration tests for Stage 1 (SHA-256 + RFC 6962 Merkle) and Stages 2-4."""

from __future__ import annotations

import json
from pathlib import Path

from backend.db.repository import ForensicRepository
from backend.pipeline.stage1_ingest import (
    build_rfc6962_merkle_tree,
    compute_file_sha256,
    run_stage1_ingest,
    verify_merkle_proof,
)
from backend.pipeline.stage2_detect import run_stage2_detect
from backend.pipeline.stage3_track import run_stage3_track
from backend.pipeline.stage4_reid import run_stage4_reid
from backend.services.translator import OfflineQueryTranslator
from scripts.generate_synthetic_case import generate_synthetic_case


def test_sha256_and_rfc6962_merkle_proofs(tmp_path: Path) -> None:
    """Verify chunked SHA-256, RFC 6962 Merkle proofs (odd leaf count), and tamper detection."""
    files = []
    digests = []
    for i in range(5):
        p = tmp_path / f"evidence_clip_{i}.bin"
        p.write_bytes(f"VIYUGAM-SYNTHETIC-CLIP-{i}-PAYLOAD".encode("utf-8") * 2048)
        files.append(p)
        digests.append(compute_file_sha256(p))

    root, proofs = build_rfc6962_merkle_tree(digests)
    assert len(root) == 64
    assert len(proofs) == 5

    # Every leaf proof must verify against the root
    for digest, proof in zip(digests, proofs):
        assert verify_merkle_proof(digest, proof) is True

    # Tamper 1 byte in clip 2 -> digest changes and Merkle proof MUST fail
    tampered = bytearray(files[2].read_bytes())
    tampered[100] ^= 0xFF
    files[2].write_bytes(bytes(tampered))
    tampered_digest = compute_file_sha256(files[2])
    assert tampered_digest != digests[2]
    assert verify_merkle_proof(tampered_digest, proofs[2]) is False


def test_offline_tamil_to_english_translation() -> None:
    """Verify offline Tamil investigative query normalizes cleanly to English."""
    translator = OfflineQueryTranslator()
    tamil_q = "நீல நிற சட்டை மற்றும் மஞ்சள் பை அணிந்த நபர் TN 45 BX 7821 வெள்ளை காரில் தப்பிச் சென்றார்"
    res = translator.normalize_to_english(tamil_q)
    assert res.source_lang == "ta"
    assert "TN 45 BX 7821" in res.translated_text
    assert "navy" in res.translated_text.lower() or "blue" in res.translated_text.lower()


def test_stages_1_to_4_end_to_end_synthetic(tmp_path: Path) -> None:
    """Run Stages 1-4 on a freshly generated synthetic pack and verify suspect detection & Re-ID."""
    pack_dir = tmp_path / "synthetic_pack"
    manifest = generate_synthetic_case(pack_dir)
    repo = ForensicRepository(tmp_path / "ledger.db")

    case = repo.create_case(
        fir_number=manifest["fir_number"],
        police_station=manifest["police_station"],
        investigating_officer=manifest["investigating_officer"],
        badge_id=manifest["badge_id"],
        suspect_photo_path=manifest["suspect_photo_path"],
        is_synthetic_demo=True,
    )

    # Stage 1: Read-only ingest + SHA-256 + RFC 6962 Merkle
    s1 = run_stage1_ingest(
        repo=repo,
        case_id=case["case_id"],
        clip_specs=manifest["clips"],
        badge_id=manifest["badge_id"],
        fir_number=manifest["fir_number"],
    )
    assert s1["clip_count"] == 4
    assert len(s1["merkle_root"]) == 64

    # Stage 2: Keyframe sampling + Detection
    s2 = run_stage2_detect(s1["clips"], sample_fps=2.0)
    assert s2["total_keyframes"] > 0
    assert s2["total_detections"] > 0

    # Stage 3: ByteTrack + sharpest keyframe crops
    tracklets = run_stage3_track(repo, case["case_id"], s2["per_clip_frames"])
    person_tracklets = [t for t in tracklets if t["object_class"] == "person"]
    vehicle_tracklets = [t for t in tracklets if t["object_class"] == "vehicle"]
    assert len(person_tracklets) >= 2
    assert len(vehicle_tracklets) >= 3

    # Stage 4: Multimodal Re-ID with Tamil query
    queries = json.loads(Path(manifest["queries_path"]).read_text(encoding="utf-8"))
    s4 = run_stage4_reid(
        suspect_photo_path=manifest["suspect_photo_path"],
        query_text_raw=queries["tamil"],
        person_tracklets=person_tracklets,
    )
    assert len(s4["results"]) >= 2
    top_match = s4["results"][0]
    assert 0.0 <= top_match.fused_confidence <= 1.0
    assert top_match.body_score > 0.50
