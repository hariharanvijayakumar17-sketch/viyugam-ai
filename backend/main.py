"""VIYUGAM AI — Offline FastAPI Forensic Workstation API & Static Tile/Evidence Mounts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.config import compute_profile, settings
from backend.db.repository import ForensicRepository
from backend.pipeline.stage7_gis import build_gis_trail
from backend.pipeline.stage8_dossier import export_forensic_dossier
from backend.services.auth_rbac import (
    SessionPrincipal,
    authenticate_fir_user,
    require_permission,
    seed_default_demo_users,
)
from backend.services.orchestrator import get_pipeline_state, run_full_pipeline
from scripts.generate_synthetic_case import generate_synthetic_case

settings.ensure_directories()
repo = ForensicRepository(settings.db_path)
seed_default_demo_users(repo)

app = FastAPI(
    title="VIYUGAM AI — Air-Gapped Forensic Investigation Workstation",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount offline static map tiles & extracted evidence frames (zero external fetches)
app.mount("/tiles", StaticFiles(directory=str(settings.tiles_dir)), name="offline_tiles")
app.mount("/data", StaticFiles(directory=str(settings.data_dir)), name="offline_data")


class LoginRequest(BaseModel):
    badge_id: str
    password: str
    fir_number: str


class AdjudicateRequest(BaseModel):
    status: str  # ACCEPTED | FLAGGED | REJECTED | HOLD
    note: str = ""


class IngestFolderRequest(BaseModel):
    fir_number: str
    police_station: str
    investigating_officer: str
    query_text: str
    suspect_photo_path: str
    anpr_csv_path: str | None = None
    fastag_csv_path: str | None = None
    clips: list[dict[str, Any]]
    is_synthetic_demo: bool = False


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "air_gapped_mode": settings.air_gapped_mode,
        "zero_cloud_egress": settings.zero_cloud_egress,
        "human_gate_threshold": settings.human_gate_threshold,
        "compute": {
            "device": compute_profile.device,
            "provider": compute_profile.provider,
            "keyframe_fps": compute_profile.keyframe_fps,
        },
    }


@app.post("/api/auth/login")
def login(req: LoginRequest) -> dict[str, Any]:
    token, principal = authenticate_fir_user(repo, req.badge_id, req.password, req.fir_number)
    return {
        "access_token": token,
        "token_type": "bearer",
        "officer": {
            "badge_id": principal.badge_id,
            "full_name": principal.full_name,
            "role": principal.role,
            "fir_number": principal.fir_number,
        },
    }


@app.get("/api/cases")
def list_cases(principal: SessionPrincipal = Depends(require_permission("read"))) -> list[dict[str, Any]]:
    all_cases = repo.list_cases()
    if principal.role == "supervisor":
        return all_cases
    return [c for c in all_cases if c["fir_number"] == principal.fir_number]


@app.post("/api/cases/synthetic/load")
def load_and_run_synthetic_demo(
    principal: SessionPrincipal = Depends(require_permission("ingest")),
) -> dict[str, Any]:
    """Generate (if needed) and run the 100% synthetic demo pack end-to-end."""
    pack_dir = settings.data_dir / "synthetic_case"
    manifest_path = pack_dir / "case_manifest.json"
    if not manifest_path.exists():
        manifest = generate_synthetic_case(pack_dir)
    else:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    existing = repo.get_case_by_fir(manifest["fir_number"])
    if existing:
        return {
            "case": existing,
            "pipeline_stages": get_pipeline_state(existing["case_id"]),
            "already_loaded": True,
        }

    queries = json.loads(Path(manifest["queries_path"]).read_text(encoding="utf-8"))
    case = repo.create_case(
        fir_number=manifest["fir_number"],
        police_station=manifest["police_station"],
        district=manifest["district"],
        investigating_officer=manifest["investigating_officer"],
        badge_id=principal.badge_id,
        suspect_photo_path=manifest["suspect_photo_path"],
        query_text_raw=queries["tamil"],
        query_language="ta",
        query_text_en=queries["english"],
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
        badge_id=principal.badge_id,
        role=principal.role,
    )
    return {
        "case": repo.get_case(case["case_id"]),
        "summary": summary,
        "pipeline_stages": get_pipeline_state(case["case_id"]),
        "already_loaded": False,
    }


@app.post("/api/cases/ingest")
def ingest_local_case(
    req: IngestFolderRequest,
    principal: SessionPrincipal = Depends(require_permission("ingest")),
) -> dict[str, Any]:
    case = repo.create_case(
        fir_number=req.fir_number,
        police_station=req.police_station,
        investigating_officer=req.investigating_officer,
        badge_id=principal.badge_id,
        suspect_photo_path=req.suspect_photo_path,
        query_text_raw=req.query_text,
        is_synthetic_demo=req.is_synthetic_demo,
    )
    summary = run_full_pipeline(
        repo=repo,
        case_id=case["case_id"],
        clip_specs=req.clips,
        suspect_photo_path=req.suspect_photo_path,
        query_text_raw=req.query_text,
        anpr_csv_path=req.anpr_csv_path,
        fastag_csv_path=req.fastag_csv_path,
        badge_id=principal.badge_id,
        role=principal.role,
    )
    return {"case": repo.get_case(case["case_id"]), "summary": summary}


@app.get("/api/cases/{case_id}/workbench")
def get_workbench_bundle(
    case_id: str,
    principal: SessionPrincipal = Depends(require_permission("read")),
) -> dict[str, Any]:
    case = repo.get_case(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    clips = repo.list_media_clips(case_id)
    merkle = repo.get_latest_merkle_batch(case_id)
    leads = repo.list_candidate_leads(case_id)
    handoffs = repo.list_handoff_links(case_id)
    offsets = repo.list_clock_offsets(case_id)
    audit_events = repo.list_audit_events(case_id)
    audit_valid, _ = repo.verify_audit_chain(case_id)
    gis = build_gis_trail(leads, handoffs)
    return {
        "case": case,
        "pipeline_stages": get_pipeline_state(case_id),
        "merkle": merkle,
        "clips": clips,
        "leads": leads,
        "handoffs": handoffs,
        "clock_offsets": offsets,
        "gis": gis,
        "audit": {"chain_verified": audit_valid, "events": audit_events},
    }


@app.post("/api/cases/{case_id}/leads/{lead_id}/adjudicate")
def adjudicate_lead(
    case_id: str,
    lead_id: str,
    req: AdjudicateRequest,
    principal: SessionPrincipal = Depends(require_permission("adjudicate")),
) -> dict[str, Any]:
    case = repo.get_case(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    updated = repo.adjudicate_lead(
        case_id=case_id,
        lead_id=lead_id,
        status=req.status.upper(),
        note=req.note,
        badge_id=principal.badge_id,
        role=principal.role,
        fir_number=case["fir_number"],
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Lead not found")
    return updated


@app.post("/api/cases/{case_id}/dossier")
def generate_dossier(
    case_id: str,
    principal: SessionPrincipal = Depends(require_permission("export_dossier")),
) -> dict[str, Any]:
    result = export_forensic_dossier(
        repo, case_id, exported_by_badge=principal.badge_id, exported_by_role=principal.role
    )
    return {
        "case_id": case_id,
        "json_sha256": result["json_sha256"],
        "pdf_sha256": result["pdf_sha256"],
        "pdf_download_url": f"/api/cases/{case_id}/dossier/pdf",
        "json_download_url": f"/api/cases/{case_id}/dossier/json",
    }


@app.get("/api/cases/{case_id}/dossier/pdf")
def download_dossier_pdf(case_id: str) -> FileResponse:
    pdf_path = settings.dossiers_dir / f"dossier_{case_id}.pdf"
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="PDF dossier not yet generated")
    return FileResponse(str(pdf_path), media_type="application/pdf", filename=pdf_path.name)


@app.get("/api/cases/{case_id}/dossier/json")
def download_dossier_json(case_id: str) -> FileResponse:
    json_path = settings.dossiers_dir / f"dossier_{case_id}.json"
    if not json_path.exists():
        raise HTTPException(status_code=404, detail="JSON dossier not yet generated")
    return FileResponse(str(json_path), media_type="application/json", filename=json_path.name)
