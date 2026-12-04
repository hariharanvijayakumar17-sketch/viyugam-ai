export interface OfficerSession {
  access_token: string;
  officer: {
    badge_id: string;
    full_name: string;
    role: "officer" | "supervisor" | "auditor";
    fir_number: string;
  };
}

export interface PipelineStageState {
  stage: number;
  name: string;
  status: "PENDING" | "RUNNING" | "DONE";
  duration_ms: number;
  detail: string;
}

export interface CandidateLead {
  lead_id: string;
  case_id: string;
  clip_id: string;
  camera_id: string;
  tracklet_id: string;
  lead_type: string;
  frame_index: number;
  frame_image_path: string;
  bbox: [number, number, number, number];
  face_score: number;
  body_score: number;
  text_score: number;
  handoff_score: number;
  fused_confidence: number;
  requires_manual_review: number;
  adjudication_status: "PENDING" | "HOLD" | "ACCEPTED" | "FLAGGED" | "REJECTED";
  adjudication_note: string;
  adjudicated_by: string | null;
  adjudicated_at_utc: string | null;
  raw_osd_utc: string;
  calibrated_ist: string;
  clock_offset_sec: number;
  clip_sha256: string;
  plate_text: string | null;
  latitude: number | null;
  longitude: number | null;
}

export interface MediaClip {
  clip_id: string;
  camera_id: string;
  camera_label: string;
  file_name: string;
  file_size_bytes: number;
  sha256_digest: string;
  duration_sec: number;
  fps: number;
  raw_osd_start_utc: string;
  merkle_leaf_index: number;
}

export interface ClockOffsetRecord {
  offset_id: string;
  camera_id: string;
  offset_sec: number;
  residual_mae_sec: number;
  inlier_count: number;
  solver_method: string;
  sidecar_sha256: string;
  evidence_pairs: Array<{
    plate_number: string;
    camera_id: string;
    anchor_camera_id: string;
    raw_osd_utc: string;
    anchor_utc: string;
    nominal_travel_sec: number;
    implied_offset_sec: number;
  }>;
}

export interface AuditEvent {
  audit_id: number;
  case_id: string;
  fir_number: string;
  badge_id: string;
  role: string;
  action: string;
  target_id: string;
  timestamp_utc: string;
  prev_entry_hash: string;
  entry_hash: string;
}

export interface WorkbenchBundle {
  case: {
    case_id: string;
    fir_number: string;
    police_station: string;
    district: string;
    investigating_officer: string;
    badge_id: string;
    suspect_photo_path: string | null;
    query_text_raw: string | null;
    query_text_en: string | null;
    is_synthetic_demo: number;
    status: string;
  };
  pipeline_stages: PipelineStageState[];
  merkle: {
    merkle_root: string;
    leaf_count: number;
  } | null;
  clips: MediaClip[];
  leads: CandidateLead[];
  handoffs: Array<{
    handoff_id: string;
    camera_id: string;
    plate_text: string;
    corridor_distance_km: number;
    avg_speed_kmh: number;
    handoff_confidence: number;
  }>;
  clock_offsets: ClockOffsetRecord[];
  gis: {
    geojson: { type: string; features: unknown[] };
    timeline: Array<{
      event_id: string;
      event_type: string;
      label: string;
      camera_id: string;
      raw_osd_utc: string;
      calibrated_ist: string;
      clock_offset_sec: number;
      confidence: number;
      adjudication_status: string;
      plate_text: string | null;
      latitude: number;
      longitude: number;
    }>;
    summary: {
      point_count: number;
      total_distance_km: number;
      dwell_minutes: number;
      anomaly_count: number;
    };
  };
  audit: {
    chain_verified: boolean;
    events: AuditEvent[];
  };
}

export function toDataUrl(absPath: string | null | undefined): string {
  if (!absPath) return "";
  const marker = "/data/";
  const idx = absPath.indexOf(marker);
  if (idx >= 0) {
    return `/data/${absPath.slice(idx + marker.length)}`;
  }
  return "";
}

async function apiFetch<T>(url: string, token?: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}`, "X-Viyugam-Token": token } : {}),
  };
  const res = await fetch(url, { ...init, headers: { ...headers, ...(init?.headers as Record<string, string>) } });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export const api = {
  login: (badge_id: string, password: string, fir_number: string) =>
    apiFetch<OfficerSession>("/api/auth/login", undefined, {
      method: "POST",
      body: JSON.stringify({ badge_id, password, fir_number }),
    }),
  listCases: (token: string) => apiFetch<Array<{ case_id: string; fir_number: string; status: string }>>("/api/cases", token),
  loadSyntheticDemo: (token: string) =>
    apiFetch<{ case: { case_id: string } }>("/api/cases/synthetic/load", token, { method: "POST" }),
  getWorkbench: (token: string, caseId: string) =>
    apiFetch<WorkbenchBundle>(`/api/cases/${caseId}/workbench`, token),
  adjudicateLead: (token: string, caseId: string, leadId: string, status: string, note: string) =>
    apiFetch<CandidateLead>(`/api/cases/${caseId}/leads/${leadId}/adjudicate`, token, {
      method: "POST",
      body: JSON.stringify({ status, note }),
    }),
  exportDossier: (token: string, caseId: string) =>
    apiFetch<{ pdf_download_url: string; json_download_url: string; pdf_sha256: string }>(
      `/api/cases/${caseId}/dossier`,
      token,
      { method: "POST" }
    ),
};
