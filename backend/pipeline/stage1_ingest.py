"""Stage 1 — Read-only forensic ingest, chunked SHA-256, RFC 6962 Merkle tree & metadata."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2

from backend.db.repository import ForensicRepository, utc_now_iso

CHUNK_SIZE = 65_536  # 64 KiB streaming hash buffer
RFC6962_LEAF_PREFIX = b"\x00"
RFC6962_NODE_PREFIX = b"\x01"


@dataclass
class MerkleProof:
    """RFC 6962 inclusion proof for a single evidence leaf."""

    leaf_index: int
    leaf_hash: str
    merkle_root: str
    audit_path: list[dict[str, str]]  # [{"position": "left"|"right", "hash": hex}]


def compute_file_sha256(file_path: Path | str) -> str:
    """Compute FIPS 180-4 SHA-256 digest of a file in read-only streaming chunks."""
    path = Path(file_path)
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(CHUNK_SIZE)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def _hash_leaf(raw_digest_hex: str) -> bytes:
    """RFC 6962 Section 2.1 leaf hash: SHA-256(0x00 || leaf_bytes)."""
    return hashlib.sha256(RFC6962_LEAF_PREFIX + bytes.fromhex(raw_digest_hex)).digest()


def _hash_children(left: bytes, right: bytes) -> bytes:
    """RFC 6962 Section 2.1 internal node hash: SHA-256(0x01 || left || right)."""
    return hashlib.sha256(RFC6962_NODE_PREFIX + left + right).digest()


def build_rfc6962_merkle_tree(leaf_digests_hex: list[str]) -> tuple[str, list[MerkleProof]]:
    """Build a binary RFC 6962 Merkle tree and return (merkle_root_hex, proofs_per_leaf)."""
    if not leaf_digests_hex:
        empty_root = hashlib.sha256(b"").hexdigest()
        return empty_root, []

    levels: list[list[bytes]] = [[_hash_leaf(d) for d in leaf_digests_hex]]
    while len(levels[-1]) > 1:
        current = levels[-1]
        next_level: list[bytes] = []
        for i in range(0, len(current), 2):
            if i + 1 < len(current):
                next_level.append(_hash_children(current[i], current[i + 1]))
            else:
                # Odd trailing node promoted directly (RFC 6962 compliant)
                next_level.append(current[i])
        levels.append(next_level)

    root_hex = levels[-1][0].hex()
    proofs: list[MerkleProof] = []

    for leaf_idx in range(len(leaf_digests_hex)):
        idx = leaf_idx
        audit_path: list[dict[str, str]] = []
        for level in levels[:-1]:
            if idx % 2 == 0:
                if idx + 1 < len(level):
                    audit_path.append({"position": "right", "hash": level[idx + 1].hex()})
            else:
                audit_path.append({"position": "left", "hash": level[idx - 1].hex()})
            idx //= 2
        proofs.append(
            MerkleProof(
                leaf_index=leaf_idx,
                leaf_hash=levels[0][leaf_idx].hex(),
                merkle_root=root_hex,
                audit_path=audit_path,
            )
        )

    return root_hex, proofs


def verify_merkle_proof(raw_digest_hex: str, proof: MerkleProof) -> bool:
    """Verify an RFC 6962 inclusion proof against its claimed Merkle root."""
    acc = _hash_leaf(raw_digest_hex)
    if acc.hex() != proof.leaf_hash:
        return False
    for step in proof.audit_path:
        sibling = bytes.fromhex(step["hash"])
        if step["position"] == "left":
            acc = _hash_children(sibling, acc)
        elif step["position"] == "right":
            acc = _hash_children(acc, sibling)
        else:
            return False
    return acc.hex() == proof.merkle_root


def probe_video_metadata(file_path: Path | str) -> dict[str, Any]:
    """Extract read-only video metadata via ffprobe (preferred) or OpenCV fallback."""
    path = Path(file_path)
    meta: dict[str, Any] = {
        "file_size_bytes": path.stat().st_size,
        "duration_sec": 0.0,
        "fps": 0.0,
        "width": 0,
        "height": 0,
        "codec": "unknown",
    }

    if shutil.which("ffprobe"):
        try:
            proc = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "quiet",
                    "-print_format",
                    "json",
                    "-show_format",
                    "-show_streams",
                    str(path),
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            parsed = json.loads(proc.stdout)
            vstreams = [s for s in parsed.get("streams", []) if s.get("codec_type") == "video"]
            if vstreams:
                vs = vstreams[0]
                meta["width"] = int(vs.get("width", 0))
                meta["height"] = int(vs.get("height", 0))
                meta["codec"] = str(vs.get("codec_name", "unknown"))
                fps_str = str(vs.get("r_frame_rate", "0/1"))
                if "/" in fps_str:
                    num, den = fps_str.split("/", 1)
                    if float(den) > 0:
                        meta["fps"] = round(float(num) / float(den), 3)
            fmt = parsed.get("format", {})
            if fmt.get("duration"):
                meta["duration_sec"] = round(float(fmt["duration"]), 3)
            if meta["width"] > 0:
                return meta
        except Exception:
            pass

    # OpenCV fallback (100% offline, zero external binaries)
    cap = cv2.VideoCapture(str(path))
    if cap.isOpened():
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
        meta["fps"] = round(fps, 3)
        meta["width"] = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        meta["height"] = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        meta["duration_sec"] = round(frame_count / fps, 3) if fps > 0 else 0.0
        fourcc_int = int(cap.get(cv2.CAP_PROP_FOURCC) or 0)
        if fourcc_int:
            codec = "".join(chr((fourcc_int >> (8 * i)) & 0xFF) for i in range(4)).strip()
            meta["codec"] = codec or "mp4v"
        cap.release()
    return meta


def run_stage1_ingest(
    repo: ForensicRepository,
    case_id: str,
    clip_specs: list[dict[str, Any]],
    badge_id: str = "SYSTEM",
    role: str = "officer",
    fir_number: str = "",
) -> dict[str, Any]:
    """Ingest clips read-only, compute SHA-256 + RFC 6962 Merkle root, and log custody."""
    ingested_clips: list[dict[str, Any]] = []
    digests: list[str] = []

    for idx, spec in enumerate(clip_specs):
        path = Path(spec["file_path"])
        if not path.exists():
            raise FileNotFoundError(f"Evidence clip not found: {path}")
        digest = compute_file_sha256(path)
        meta = probe_video_metadata(path)
        digests.append(digest)

        clip_record = {
            "case_id": case_id,
            "camera_id": spec["camera_id"],
            "camera_label": spec.get("camera_label", spec["camera_id"]),
            "latitude": spec.get("latitude"),
            "longitude": spec.get("longitude"),
            "file_path": str(path.resolve()),
            "file_name": path.name,
            "file_size_bytes": meta["file_size_bytes"],
            "sha256_digest": digest,
            "duration_sec": meta["duration_sec"],
            "fps": meta["fps"],
            "width": meta["width"],
            "height": meta["height"],
            "raw_osd_start_utc": spec.get("raw_osd_start_utc", utc_now_iso()),
            "codec": meta["codec"],
            "merkle_leaf_index": idx,
            "ingested_at_utc": utc_now_iso(),
        }
        clip_id = repo.insert_media_clip(clip_record)
        clip_record["clip_id"] = clip_id
        ingested_clips.append(clip_record)

    merkle_root, proofs = build_rfc6962_merkle_tree(digests)
    proofs_dict = {
        ingested_clips[p.leaf_index]["clip_id"]: {
            "leaf_index": p.leaf_index,
            "leaf_hash": p.leaf_hash,
            "merkle_root": p.merkle_root,
            "audit_path": p.audit_path,
        }
        for p in proofs
    }
    batch_id = repo.insert_merkle_batch(case_id, merkle_root, len(ingested_clips), proofs_dict)

    if fir_number:
        repo.append_audit_event(
            case_id=case_id,
            fir_number=fir_number,
            badge_id=badge_id,
            role=role,
            action="STAGE1_INGEST_LOCKED",
            target_id=batch_id,
            payload={"merkle_root": merkle_root, "clip_count": len(ingested_clips)},
        )

    return {
        "batch_id": batch_id,
        "merkle_root": merkle_root,
        "clip_count": len(ingested_clips),
        "clips": ingested_clips,
        "proofs": proofs_dict,
    }
