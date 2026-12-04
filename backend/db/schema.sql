-- VIYUGAM AI — Offline Forensic SQLite Ledger Schema
-- Strict foreign keys, WAL mode, append-only hash-chained officer_audit_log

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    fir_number TEXT NOT NULL UNIQUE,
    police_station TEXT NOT NULL,
    district TEXT NOT NULL DEFAULT 'Chennai',
    investigating_officer TEXT NOT NULL,
    badge_id TEXT NOT NULL,
    suspect_photo_path TEXT,
    suspect_photo_sha256 TEXT,
    query_text_raw TEXT,
    query_language TEXT DEFAULT 'en',
    query_text_en TEXT,
    is_synthetic_demo INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'CREATED',
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fir_users (
    user_id TEXT PRIMARY KEY,
    badge_id TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('officer', 'supervisor', 'auditor')),
    assigned_fir_number TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS media_clips (
    clip_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    camera_id TEXT NOT NULL,
    camera_label TEXT NOT NULL,
    latitude REAL,
    longitude REAL,
    file_path TEXT NOT NULL,
    file_name TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    sha256_digest TEXT NOT NULL,
    duration_sec REAL NOT NULL DEFAULT 0.0,
    fps REAL NOT NULL DEFAULT 0.0,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    raw_osd_start_utc TEXT NOT NULL,
    codec TEXT DEFAULT 'unknown',
    merkle_leaf_index INTEGER,
    ingested_at_utc TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS merkle_batches (
    batch_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    merkle_root TEXT NOT NULL,
    leaf_count INTEGER NOT NULL,
    algorithm TEXT NOT NULL DEFAULT 'RFC6962-SHA256',
    proofs_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS tracklets (
    tracklet_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    clip_id TEXT NOT NULL,
    camera_id TEXT NOT NULL,
    object_class TEXT NOT NULL CHECK (object_class IN ('person', 'vehicle', 'plate')),
    local_track_id INTEGER NOT NULL,
    start_frame INTEGER NOT NULL,
    end_frame INTEGER NOT NULL,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    keyframes_json TEXT NOT NULL,
    bbox_trajectory_json TEXT NOT NULL,
    plate_text TEXT,
    plate_confidence REAL DEFAULT 0.0,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE,
    FOREIGN KEY (clip_id) REFERENCES media_clips(clip_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS embeddings (
    embedding_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    tracklet_id TEXT NOT NULL,
    modality TEXT NOT NULL CHECK (modality IN ('face_arcface', 'body_clip', 'text_clip')),
    model_name TEXT NOT NULL,
    vector_dim INTEGER NOT NULL,
    vector_blob BLOB NOT NULL,
    quality_score REAL NOT NULL DEFAULT 1.0,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE,
    FOREIGN KEY (tracklet_id) REFERENCES tracklets(tracklet_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS handoff_links (
    handoff_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    person_tracklet_id TEXT NOT NULL,
    vehicle_tracklet_id TEXT NOT NULL,
    camera_id TEXT NOT NULL,
    proximity_px REAL NOT NULL,
    dwell_to_departure_sec REAL NOT NULL,
    plate_text TEXT,
    plate_regex_valid INTEGER NOT NULL DEFAULT 0,
    fastag_matches_json TEXT NOT NULL DEFAULT '[]',
    corridor_distance_km REAL DEFAULT 0.0,
    avg_speed_kmh REAL DEFAULT 0.0,
    speed_anomaly INTEGER NOT NULL DEFAULT 0,
    handoff_confidence REAL NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE,
    FOREIGN KEY (person_tracklet_id) REFERENCES tracklets(tracklet_id) ON DELETE CASCADE,
    FOREIGN KEY (vehicle_tracklet_id) REFERENCES tracklets(tracklet_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS clock_offsets (
    offset_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    camera_id TEXT NOT NULL,
    offset_sec REAL NOT NULL,
    residual_mae_sec REAL NOT NULL DEFAULT 0.0,
    inlier_count INTEGER NOT NULL DEFAULT 0,
    solver_method TEXT NOT NULL DEFAULT 'RANSAC-HUBER',
    evidence_pairs_json TEXT NOT NULL,
    sidecar_path TEXT NOT NULL,
    sidecar_sha256 TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS candidate_leads (
    lead_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    clip_id TEXT NOT NULL,
    camera_id TEXT NOT NULL,
    tracklet_id TEXT NOT NULL,
    lead_type TEXT NOT NULL CHECK (lead_type IN ('person_sighting', 'vehicle_handoff', 'toll_corridor')),
    frame_index INTEGER NOT NULL,
    frame_image_path TEXT NOT NULL,
    bbox_json TEXT NOT NULL,
    face_score REAL NOT NULL DEFAULT 0.0,
    body_score REAL NOT NULL DEFAULT 0.0,
    text_score REAL NOT NULL DEFAULT 0.0,
    handoff_score REAL NOT NULL DEFAULT 0.0,
    fused_confidence REAL NOT NULL,
    requires_manual_review INTEGER NOT NULL DEFAULT 1,
    adjudication_status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (adjudication_status IN ('PENDING', 'HOLD', 'ACCEPTED', 'FLAGGED', 'REJECTED')),
    adjudication_note TEXT DEFAULT '',
    adjudicated_by TEXT,
    adjudicated_at_utc TEXT,
    raw_osd_utc TEXT NOT NULL,
    calibrated_ist TEXT NOT NULL,
    clock_offset_sec REAL NOT NULL DEFAULT 0.0,
    clip_sha256 TEXT NOT NULL,
    plate_text TEXT,
    latitude REAL,
    longitude REAL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE,
    FOREIGN KEY (clip_id) REFERENCES media_clips(clip_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS officer_audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL,
    fir_number TEXT NOT NULL,
    badge_id TEXT NOT NULL,
    role TEXT NOT NULL,
    action TEXT NOT NULL,
    target_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    timestamp_utc TEXT NOT NULL,
    prev_entry_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_media_clips_case ON media_clips(case_id);
CREATE INDEX IF NOT EXISTS idx_tracklets_case ON tracklets(case_id);
CREATE INDEX IF NOT EXISTS idx_leads_case ON candidate_leads(case_id);
CREATE INDEX IF NOT EXISTS idx_audit_case ON officer_audit_log(case_id);
