"""Parameterized SQLite repository and append-only hash-chained audit writer."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.config import settings

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
GENESIS_AUDIT_HASH = "0" * 64


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class ForensicRepository:
    """Thread-safe parameterized SQLite ledger for VIYUGAM AI."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else settings.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        with self.connect() as conn:
            conn.executescript(schema_sql)

    # ------------------------------------------------------------------
    # Cases
    # ------------------------------------------------------------------
    def create_case(
        self,
        fir_number: str,
        police_station: str,
        investigating_officer: str,
        badge_id: str,
        district: str = "Chennai",
        suspect_photo_path: str | None = None,
        suspect_photo_sha256: str | None = None,
        query_text_raw: str | None = None,
        query_language: str = "en",
        query_text_en: str | None = None,
        is_synthetic_demo: bool = False,
        case_id: str | None = None,
    ) -> dict[str, Any]:
        cid = case_id or f"case-{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO cases (
                    case_id, fir_number, police_station, district,
                    investigating_officer, badge_id, suspect_photo_path,
                    suspect_photo_sha256, query_text_raw, query_language,
                    query_text_en, is_synthetic_demo, status,
                    created_at_utc, updated_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    fir_number,
                    police_station,
                    district,
                    investigating_officer,
                    badge_id,
                    suspect_photo_path,
                    suspect_photo_sha256,
                    query_text_raw,
                    query_language,
                    query_text_en or query_text_raw,
                    1 if is_synthetic_demo else 0,
                    "CREATED",
                    now,
                    now,
                ),
            )
        return self.get_case(cid)  # type: ignore[return-value]

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
            return dict(row) if row else None

    def get_case_by_fir(self, fir_number: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM cases WHERE fir_number = ?", (fir_number,)).fetchone()
            return dict(row) if row else None

    def list_cases(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM cases ORDER BY created_at_utc DESC").fetchall()
            return [dict(r) for r in rows]

    def update_case_status(self, case_id: str, status: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE cases SET status = ?, updated_at_utc = ? WHERE case_id = ?",
                (status, utc_now_iso(), case_id),
            )

    # ------------------------------------------------------------------
    # FIR Users (RBAC)
    # ------------------------------------------------------------------
    def upsert_fir_user(
        self,
        badge_id: str,
        full_name: str,
        role: str,
        assigned_fir_number: str,
        password_salt: str,
        password_hash: str,
    ) -> dict[str, Any]:
        uid = f"usr-{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT user_id FROM fir_users WHERE badge_id = ?", (badge_id,)
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE fir_users
                    SET full_name = ?, role = ?, assigned_fir_number = ?,
                        password_salt = ?, password_hash = ?, is_active = 1
                    WHERE badge_id = ?
                    """,
                    (full_name, role, assigned_fir_number, password_salt, password_hash, badge_id),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO fir_users (
                        user_id, badge_id, full_name, role, assigned_fir_number,
                        password_salt, password_hash, is_active, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (uid, badge_id, full_name, role, assigned_fir_number, password_salt, password_hash, now),
                )
        return self.get_fir_user(badge_id)  # type: ignore[return-value]

    def get_fir_user(self, badge_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM fir_users WHERE badge_id = ?", (badge_id,)).fetchone()
            return dict(row) if row else None

    # ------------------------------------------------------------------
    # Media Clips & Merkle Batches
    # ------------------------------------------------------------------
    def insert_media_clip(self, clip: dict[str, Any]) -> str:
        clip_id = clip.get("clip_id") or f"clip-{uuid.uuid4().hex[:10]}"
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO media_clips (
                    clip_id, case_id, camera_id, camera_label, latitude, longitude,
                    file_path, file_name, file_size_bytes, sha256_digest,
                    duration_sec, fps, width, height, raw_osd_start_utc,
                    codec, merkle_leaf_index, ingested_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clip_id,
                    clip["case_id"],
                    clip["camera_id"],
                    clip.get("camera_label", clip["camera_id"]),
                    clip.get("latitude"),
                    clip.get("longitude"),
                    clip["file_path"],
                    clip["file_name"],
                    clip["file_size_bytes"],
                    clip["sha256_digest"],
                    clip.get("duration_sec", 0.0),
                    clip.get("fps", 0.0),
                    clip.get("width", 0),
                    clip.get("height", 0),
                    clip["raw_osd_start_utc"],
                    clip.get("codec", "unknown"),
                    clip.get("merkle_leaf_index"),
                    clip.get("ingested_at_utc", utc_now_iso()),
                ),
            )
        return clip_id

    def list_media_clips(self, case_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM media_clips WHERE case_id = ? ORDER BY merkle_leaf_index ASC, clip_id ASC",
                (case_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def insert_merkle_batch(
        self, case_id: str, merkle_root: str, leaf_count: int, proofs: dict[str, Any]
    ) -> str:
        batch_id = f"merkle-{uuid.uuid4().hex[:10]}"
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO merkle_batches (
                    batch_id, case_id, merkle_root, leaf_count, algorithm, proofs_json, created_at_utc
                ) VALUES (?, ?, ?, ?, 'RFC6962-SHA256', ?, ?)
                """,
                (batch_id, case_id, merkle_root, leaf_count, json.dumps(proofs), utc_now_iso()),
            )
        return batch_id

    def get_latest_merkle_batch(self, case_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM merkle_batches WHERE case_id = ? ORDER BY created_at_utc DESC LIMIT 1",
                (case_id,),
            ).fetchone()
            if not row:
                return None
            data = dict(row)
            data["proofs"] = json.loads(data["proofs_json"])
            return data

    # ------------------------------------------------------------------
    # Tracklets, Handoffs, Clock Offsets, Candidate Leads
    # ------------------------------------------------------------------
    def insert_tracklet(self, tracklet: dict[str, Any]) -> str:
        tid = tracklet.get("tracklet_id") or f"trk-{uuid.uuid4().hex[:10]}"
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO tracklets (
                    tracklet_id, case_id, clip_id, camera_id, object_class,
                    local_track_id, start_frame, end_frame, start_sec, end_sec,
                    keyframes_json, bbox_trajectory_json, plate_text, plate_confidence,
                    created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tid,
                    tracklet["case_id"],
                    tracklet["clip_id"],
                    tracklet["camera_id"],
                    tracklet["object_class"],
                    tracklet["local_track_id"],
                    tracklet["start_frame"],
                    tracklet["end_frame"],
                    tracklet["start_sec"],
                    tracklet["end_sec"],
                    json.dumps(tracklet.get("keyframes", [])),
                    json.dumps(tracklet.get("bbox_trajectory", [])),
                    tracklet.get("plate_text"),
                    tracklet.get("plate_confidence", 0.0),
                    utc_now_iso(),
                ),
            )
        return tid

    def list_tracklets(self, case_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM tracklets WHERE case_id = ?", (case_id,)).fetchall()
            results = []
            for r in rows:
                d = dict(r)
                d["keyframes"] = json.loads(d["keyframes_json"])
                d["bbox_trajectory"] = json.loads(d["bbox_trajectory_json"])
                results.append(d)
            return results

    def insert_handoff_link(self, link: dict[str, Any]) -> str:
        hid = link.get("handoff_id") or f"hoff-{uuid.uuid4().hex[:10]}"
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO handoff_links (
                    handoff_id, case_id, person_tracklet_id, vehicle_tracklet_id,
                    camera_id, proximity_px, dwell_to_departure_sec, plate_text,
                    plate_regex_valid, fastag_matches_json, corridor_distance_km,
                    avg_speed_kmh, speed_anomaly, handoff_confidence, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hid,
                    link["case_id"],
                    link["person_tracklet_id"],
                    link["vehicle_tracklet_id"],
                    link["camera_id"],
                    link["proximity_px"],
                    link["dwell_to_departure_sec"],
                    link.get("plate_text"),
                    1 if link.get("plate_regex_valid") else 0,
                    json.dumps(link.get("fastag_matches", [])),
                    link.get("corridor_distance_km", 0.0),
                    link.get("avg_speed_kmh", 0.0),
                    1 if link.get("speed_anomaly") else 0,
                    link["handoff_confidence"],
                    utc_now_iso(),
                ),
            )
        return hid

    def list_handoff_links(self, case_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM handoff_links WHERE case_id = ?", (case_id,)
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["fastag_matches"] = json.loads(d["fastag_matches_json"])
                out.append(d)
            return out

    def insert_clock_offset(self, offset: dict[str, Any]) -> str:
        oid = offset.get("offset_id") or f"clk-{uuid.uuid4().hex[:10]}"
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO clock_offsets (
                    offset_id, case_id, camera_id, offset_sec, residual_mae_sec,
                    inlier_count, solver_method, evidence_pairs_json,
                    sidecar_path, sidecar_sha256, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    oid,
                    offset["case_id"],
                    offset["camera_id"],
                    offset["offset_sec"],
                    offset.get("residual_mae_sec", 0.0),
                    offset.get("inlier_count", 0),
                    offset.get("solver_method", "RANSAC-HUBER"),
                    json.dumps(offset.get("evidence_pairs", [])),
                    offset["sidecar_path"],
                    offset["sidecar_sha256"],
                    utc_now_iso(),
                ),
            )
        return oid

    def list_clock_offsets(self, case_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM clock_offsets WHERE case_id = ? ORDER BY camera_id ASC",
                (case_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["evidence_pairs"] = json.loads(d["evidence_pairs_json"])
                out.append(d)
            return out

    def insert_candidate_lead(self, lead: dict[str, Any]) -> str:
        lid = lead.get("lead_id") or f"lead-{uuid.uuid4().hex[:10]}"
        fused = float(lead["fused_confidence"])
        requires_review = 1 if fused < settings.human_gate_threshold else 0
        default_status = "HOLD" if requires_review else "PENDING"
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO candidate_leads (
                    lead_id, case_id, clip_id, camera_id, tracklet_id, lead_type,
                    frame_index, frame_image_path, bbox_json, face_score, body_score,
                    text_score, handoff_score, fused_confidence, requires_manual_review,
                    adjudication_status, adjudication_note, raw_osd_utc, calibrated_ist,
                    clock_offset_sec, clip_sha256, plate_text, latitude, longitude,
                    created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lid,
                    lead["case_id"],
                    lead["clip_id"],
                    lead["camera_id"],
                    lead["tracklet_id"],
                    lead["lead_type"],
                    lead["frame_index"],
                    lead["frame_image_path"],
                    json.dumps(lead.get("bbox", [0, 0, 0, 0])),
                    lead.get("face_score", 0.0),
                    lead.get("body_score", 0.0),
                    lead.get("text_score", 0.0),
                    lead.get("handoff_score", 0.0),
                    fused,
                    requires_review,
                    lead.get("adjudication_status", default_status),
                    lead.get("adjudication_note", ""),
                    lead["raw_osd_utc"],
                    lead["calibrated_ist"],
                    lead.get("clock_offset_sec", 0.0),
                    lead["clip_sha256"],
                    lead.get("plate_text"),
                    lead.get("latitude"),
                    lead.get("longitude"),
                    utc_now_iso(),
                ),
            )
        return lid

    def list_candidate_leads(self, case_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM candidate_leads WHERE case_id = ? ORDER BY calibrated_ist ASC",
                (case_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["bbox"] = json.loads(d["bbox_json"])
                out.append(d)
            return out

    def adjudicate_lead(
        self,
        case_id: str,
        lead_id: str,
        status: str,
        note: str,
        badge_id: str,
        role: str,
        fir_number: str,
    ) -> dict[str, Any] | None:
        if status not in ("ACCEPTED", "FLAGGED", "REJECTED", "HOLD"):
            raise ValueError(f"Invalid adjudication status: {status}")
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE candidate_leads
                SET adjudication_status = ?, adjudication_note = ?,
                    adjudicated_by = ?, adjudicated_at_utc = ?
                WHERE lead_id = ? AND case_id = ?
                """,
                (status, note, badge_id, now, lead_id, case_id),
            )
            row = conn.execute(
                "SELECT * FROM candidate_leads WHERE lead_id = ? AND case_id = ?",
                (lead_id, case_id),
            ).fetchone()
        if not row:
            return None
        self.append_audit_event(
            case_id=case_id,
            fir_number=fir_number,
            badge_id=badge_id,
            role=role,
            action=f"LEAD_{status}",
            target_id=lead_id,
            payload={"status": status, "note": note},
        )
        d = dict(row)
        d["bbox"] = json.loads(d["bbox_json"])
        return d

    # ------------------------------------------------------------------
    # Append-Only Hash-Chained Officer Audit Log
    # ------------------------------------------------------------------
    def append_audit_event(
        self,
        case_id: str,
        fir_number: str,
        badge_id: str,
        role: str,
        action: str,
        target_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Append an immutable hash-chained record to officer_audit_log."""
        ts = utc_now_iso()
        payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        with self.connect() as conn:
            prev = conn.execute(
                "SELECT entry_hash FROM officer_audit_log WHERE case_id = ? ORDER BY audit_id DESC LIMIT 1",
                (case_id,),
            ).fetchone()
            prev_hash = prev["entry_hash"] if prev else GENESIS_AUDIT_HASH
            canonical = f"{prev_hash}|{case_id}|{fir_number}|{badge_id}|{role}|{action}|{target_id}|{payload_json}|{ts}"
            entry_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            cur = conn.execute(
                """
                INSERT INTO officer_audit_log (
                    case_id, fir_number, badge_id, role, action, target_id,
                    payload_json, timestamp_utc, prev_entry_hash, entry_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    case_id,
                    fir_number,
                    badge_id,
                    role,
                    action,
                    target_id,
                    payload_json,
                    ts,
                    prev_hash,
                    entry_hash,
                ),
            )
            audit_id = cur.lastrowid
        return {
            "audit_id": audit_id,
            "case_id": case_id,
            "fir_number": fir_number,
            "badge_id": badge_id,
            "role": role,
            "action": action,
            "target_id": target_id,
            "payload": payload,
            "timestamp_utc": ts,
            "prev_entry_hash": prev_hash,
            "entry_hash": entry_hash,
        }

    def list_audit_events(self, case_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM officer_audit_log WHERE case_id = ? ORDER BY audit_id ASC",
                (case_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["payload"] = json.loads(d["payload_json"])
                out.append(d)
            return out

    def verify_audit_chain(self, case_id: str) -> tuple[bool, int]:
        """Recompute every SHA-256 chain link in officer_audit_log for a case."""
        events = self.list_audit_events(case_id)
        expected_prev = GENESIS_AUDIT_HASH
        for ev in events:
            if ev["prev_entry_hash"] != expected_prev:
                return False, len(events)
            canonical = (
                f"{ev['prev_entry_hash']}|{ev['case_id']}|{ev['fir_number']}|"
                f"{ev['badge_id']}|{ev['role']}|{ev['action']}|{ev['target_id']}|"
                f"{ev['payload_json']}|{ev['timestamp_utc']}"
            )
            recomputed = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            if recomputed != ev["entry_hash"]:
                return False, len(events)
            expected_prev = ev["entry_hash"]
        return True, len(events)
