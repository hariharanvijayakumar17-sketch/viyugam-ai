"""Stage 8 — Self-Contained Forensic Case Dossier Exporter (JSON + Printable PDF)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.config import settings
from backend.db.repository import ForensicRepository, utc_now_iso
from backend.pipeline.stage7_gis import build_gis_trail


def export_forensic_dossier(
    repo: ForensicRepository,
    case_id: str,
    exported_by_badge: str = "SYSTEM",
    exported_by_role: str = "officer",
) -> dict[str, Any]:
    """Generate self-contained JSON + printable PDF Forensic Case Dossier."""
    case = repo.get_case(case_id)
    if not case:
        raise ValueError(f"Case not found: {case_id}")

    clips = repo.list_media_clips(case_id)
    merkle = repo.get_latest_merkle_batch(case_id)
    offsets = repo.list_clock_offsets(case_id)
    handoffs = repo.list_handoff_links(case_id)
    leads = repo.list_candidate_leads(case_id)
    audit_events = repo.list_audit_events(case_id)
    audit_valid, audit_count = repo.verify_audit_chain(case_id)
    gis = build_gis_trail(leads, handoffs)

    generated_at = utc_now_iso()
    dossier_payload: dict[str, Any] = {
        "dossier_version": "1.0.0",
        "generated_at_utc": generated_at,
        "exported_by_badge": exported_by_badge,
        "air_gapped_workstation": True,
        "is_synthetic_demo": bool(case["is_synthetic_demo"]),
        "synthetic_disclaimer": (
            "[SYNTHETIC DEMO] Generated from synthetic test pack — zero real police or citizen data."
            if case["is_synthetic_demo"]
            else "Official Offline Investigation Export"
        ),
        "case_metadata": case,
        "cryptographic_custody": {
            "algorithm": "FIPS-180-4-SHA256 + RFC6962-Merkle",
            "merkle_root": merkle["merkle_root"] if merkle else "",
            "leaf_count": merkle["leaf_count"] if merkle else 0,
            "clips": [
                {
                    "clip_id": c["clip_id"],
                    "camera_id": c["camera_id"],
                    "file_name": c["file_name"],
                    "file_size_bytes": c["file_size_bytes"],
                    "sha256_digest": c["sha256_digest"],
                    "merkle_leaf_index": c["merkle_leaf_index"],
                    "inclusion_proof": (merkle["proofs"].get(c["clip_id"]) if merkle else None),
                }
                for c in clips
            ],
        },
        "clock_calibration_annexure": offsets,
        "handoff_and_toll_corridor": handoffs,
        "gis_trail_summary": gis["summary"],
        "candidate_leads": leads,
        "officer_audit_log": {
            "chain_verified": audit_valid,
            "event_count": audit_count,
            "events": audit_events,
        },
        "statutory_draft_metadata": {
            "notice": "OFFICER-REVIEWED DRAFT — Must be verified, completed, and signed by the Competent Officer / Expert before court filing.",
            "bsa_2023_sec_63_4_part_a": {
                "fir_number": case["fir_number"],
                "police_station": case["police_station"],
                "device_description": "Air-Gapped VIYUGAM AI Forensic Workstation (Read-Only Evidence Mount)",
                "hash_algorithm": "SHA-256 (FIPS 180-4)",
                "merkle_root": merkle["merkle_root"] if merkle else "",
                "raw_bitstream_unmodified": True,
            },
            "bsa_2023_sec_63_4_part_b": {
                "expert_verification_status": "PENDING_OFFICER_SIGNATURE",
                "audit_chain_intact": audit_valid,
            },
            "bnss_2023_sec_193_3_i": {
                "electronic_evidence_inventory_count": len(clips),
                "adjudicated_leads_accepted": sum(1 for l in leads if l["adjudication_status"] == "ACCEPTED"),
                "adjudicated_leads_flagged": sum(1 for l in leads if l["adjudication_status"] == "FLAGGED"),
                "adjudicated_leads_rejected": sum(1 for l in leads if l["adjudication_status"] == "REJECTED"),
            },
        },
    }

    settings.dossiers_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.dossiers_dir / f"dossier_{case_id}.json"
    pdf_path = settings.dossiers_dir / f"dossier_{case_id}.pdf"

    json_text = json.dumps(dossier_payload, indent=2, ensure_ascii=False)
    json_path.write_text(json_text, encoding="utf-8")
    json_sha256 = hashlib.sha256(json_text.encode("utf-8")).hexdigest()

    _render_pdf_dossier(pdf_path, dossier_payload, json_sha256)
    pdf_sha256 = hashlib.sha256(pdf_path.read_bytes()).hexdigest()

    repo.append_audit_event(
        case_id=case_id,
        fir_number=case["fir_number"],
        badge_id=exported_by_badge,
        role=exported_by_role,
        action="STAGE8_DOSSIER_EXPORTED",
        target_id=case_id,
        payload={"json_sha256": json_sha256, "pdf_sha256": pdf_sha256},
    )

    return {
        "case_id": case_id,
        "json_path": str(json_path),
        "json_sha256": json_sha256,
        "pdf_path": str(pdf_path),
        "pdf_sha256": pdf_sha256,
        "dossier": dossier_payload,
    }


def _render_pdf_dossier(pdf_path: Path, data: dict[str, Any], json_sha256: str) -> None:
    """Render a crisp, neutral light-paper printable forensic PDF dossier."""
    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ViyugamTitle",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=colors.HexColor("#111827"),
        spaceAfter=4,
    )
    h2_style = ParagraphStyle(
        "ViyugamH2",
        parent=styles["Heading2"],
        fontSize=11,
        textColor=colors.HexColor("#0F4C81"),
        spaceBefore=10,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "ViyugamBody",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#1F2937"),
    )
    mono_style = ParagraphStyle(
        "ViyugamMono",
        parent=styles["Code"],
        fontName="Courier",
        fontSize=7.5,
        leading=10,
        textColor=colors.HexColor("#111827"),
    )

    case = data["case_metadata"]
    story: list[Any] = [
        Paragraph("VIYUGAM AI — FORENSIC CASE DOSSIER", title_style),
        Paragraph(data["synthetic_disclaimer"], body_style),
        Spacer(1, 4 * mm),
        Paragraph(
            f"<b>FIR No.:</b> {case['fir_number']} &nbsp;|&nbsp; "
            f"<b>Station:</b> {case['police_station']} &nbsp;|&nbsp; "
            f"<b>IO:</b> {case['investigating_officer']} ({case['badge_id']})",
            body_style,
        ),
        Paragraph(
            f"<b>Generated (UTC):</b> {data['generated_at_utc']} &nbsp;|&nbsp; "
            f"<b>JSON Dossier SHA-256:</b> {json_sha256[:24]}...",
            mono_style,
        ),
    ]

    # Section 1: Cryptographic Chain of Custody
    custody = data["cryptographic_custody"]
    story.append(Paragraph("1. Cryptographic Chain of Custody (SHA-256 & RFC 6962 Merkle)", h2_style))
    story.append(Paragraph(f"Case Merkle Root: {custody['merkle_root']}", mono_style))
    story.append(Spacer(1, 2 * mm))
    clip_rows = [["Cam", "File", "Size (B)", "SHA-256 Digest (Prefix)"]]
    for c in custody["clips"]:
        clip_rows.append(
            [c["camera_id"], c["file_name"], str(c["file_size_bytes"]), c["sha256_digest"][:32] + "..."]
        )
    t_clips = Table(clip_rows, colWidths=[24 * mm, 52 * mm, 24 * mm, 76 * mm])
    t_clips.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Courier"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(t_clips)

    # Section 2: Clock Calibration Annexure
    story.append(Paragraph("2. NTP-Less DVR Clock Calibration Annexure (Bit-Preserving)", h2_style))
    clk_rows = [["Camera", "Offset (s)", "MAE (s)", "Inliers", "Solver"]]
    for o in data["clock_calibration_annexure"]:
        clk_rows.append(
            [
                o["camera_id"],
                f"{o['offset_sec']:+.2f}",
                f"{o['residual_mae_sec']:.2f}",
                str(o["inlier_count"]),
                o["solver_method"],
            ]
        )
    t_clk = Table(clk_rows, colWidths=[30 * mm, 32 * mm, 28 * mm, 26 * mm, 60 * mm])
    t_clk.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Courier"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(t_clk)

    # Section 3: Officer Adjudication & Statutory Draft
    story.append(Paragraph("3. Officer Adjudication & Statutory Draft (BSA s.63(4) / BNSS s.193(3)(i))", h2_style))
    audit = data["officer_audit_log"]
    story.append(
        Paragraph(
            f"Audit Chain Intact: <b>{audit['chain_verified']}</b> ({audit['event_count']} hash-chained records). "
            f"<i>{data['statutory_draft_metadata']['notice']}</i>",
            body_style,
        )
    )
    doc.build(story)
