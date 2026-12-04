import { useState } from "react";
import { Check, Copy, Eye, EyeOff, ZoomIn, ZoomOut } from "lucide-react";
import { toDataUrl, type CandidateLead } from "../lib/api";

interface EvidenceInspectorProps {
  lead: CandidateLead | null;
  suspectPhotoPath: string | null;
  showBbox: boolean;
  onToggleBbox: () => void;
}

export function EvidenceInspector({
  lead,
  suspectPhotoPath,
  showBbox,
  onToggleBbox,
}: EvidenceInspectorProps) {
  const [zoom, setZoom] = useState(1);
  const [copied, setCopied] = useState(false);

  if (!lead) {
    return (
      <div className="forensic-card flex h-full items-center justify-center p-8 text-sm text-[#4B5563]">
        Select a candidate lead from the left ledger to inspect the raw uncropped frame and SHA-256 digest.
      </div>
    );
  }

  const frameUrl = toDataUrl(lead.frame_image_path);
  const refUrl = toDataUrl(suspectPhotoPath);
  const [x1, y1, x2, y2] = lead.bbox;

  const copyHash = () => {
    navigator.clipboard?.writeText(lead.clip_sha256);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className="forensic-card flex h-full flex-col overflow-hidden">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#D5DCE4] bg-[#F8FAFC] px-3 py-2">
        <div className="flex items-center gap-2 text-xs">
          <span className="font-semibold text-[#111827]">{lead.camera_id}</span>
          <span className="text-[#D5DCE4]">|</span>
          <span className="forensic-mono text-[#4B5563]">FRAME #{lead.frame_index}</span>
          {lead.plate_text && (
            <span className="forensic-mono rounded border border-[#0F4C81] bg-white px-2 py-0.5 text-[11px] font-semibold text-[#0F4C81]">
              PLATE: {lead.plate_text}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onToggleBbox}
            className="flex items-center gap-1 rounded border border-[#D5DCE4] bg-white px-2 py-1 text-xs text-[#111827] hover:bg-[#F4F6F8]"
          >
            {showBbox ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
            <span>{showBbox ? "BBox ON (B)" : "Raw Frame (B)"}</span>
          </button>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(1, Number((z - 0.25).toFixed(2))))}
            className="rounded border border-[#D5DCE4] bg-white p-1 text-[#4B5563] hover:bg-[#F4F6F8]"
            title="Zoom Out"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <span className="forensic-mono w-10 text-center text-[11px] text-[#4B5563]">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(2.5, Number((z + 0.25).toFixed(2))))}
            className="rounded border border-[#D5DCE4] bg-white p-1 text-[#4B5563] hover:bg-[#F4F6F8]"
            title="Zoom In"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Side-by-side Raw Uncropped Frame + Suspect Reference Thumbnail */}
      <div className="grid flex-1 grid-cols-1 gap-3 overflow-auto p-3 lg:grid-cols-4">
        <div className="relative overflow-auto rounded border border-[#D5DCE4] bg-[#E5E7EB] lg:col-span-3">
          <div
            className="relative inline-block origin-top-left"
            style={{ transform: `scale(${zoom})` }}
          >
            <img
              src={frameUrl}
              alt={`Raw frame ${lead.frame_index}`}
              className="block max-w-full select-none"
            />
            {showBbox && x2 > x1 && y2 > y1 && (
              <div
                className="pointer-events-none absolute border-2 border-[#0F4C81]"
                style={{
                  left: `${(x1 / 640) * 100}%`,
                  top: `${(y1 / 360) * 100}%`,
                  width: `${((x2 - x1) / 640) * 100}%`,
                  height: `${((y2 - y1) / 360) * 100}%`,
                }}
              />
            )}
          </div>
        </div>

        <div className="flex flex-col gap-3">
          <div className="rounded border border-[#D5DCE4] bg-[#F8FAFC] p-2">
            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#4B5563]">
              Suspect Reference
            </div>
            {refUrl ? (
              <img
                src={refUrl}
                alt="Suspect reference"
                className="w-full rounded border border-[#D5DCE4] object-cover"
              />
            ) : (
              <div className="flex h-32 items-center justify-center text-xs text-[#4B5563]">
                No reference image
              </div>
            )}
          </div>

          <div className="rounded border border-[#D5DCE4] bg-white p-2.5 text-xs">
            <div className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-[#4B5563]">
              Confidence Breakdown
            </div>
            <div className="space-y-1.5 forensic-mono">
              <div className="flex justify-between">
                <span className="text-[#4B5563]">FUSED:</span>
                <span className="font-semibold text-[#111827]">{lead.fused_confidence.toFixed(4)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#4B5563]">FACE (ArcFace):</span>
                <span>{lead.face_score.toFixed(4)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#4B5563]">BODY (CLIP):</span>
                <span>{lead.body_score.toFixed(4)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#4B5563]">TEXT (Ta→En):</span>
                <span>{lead.text_score.toFixed(4)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#4B5563]">HANDOFF:</span>
                <span>{lead.handoff_score.toFixed(4)}</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Footer: Raw OSD vs Calibrated IST + SHA-256 Digest */}
      <div className="border-t border-[#D5DCE4] bg-[#F8FAFC] px-3 py-2 text-xs">
        <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
          <div className="space-y-0.5">
            <div className="text-[11px] font-semibold uppercase text-[#4B5563]">
              Clock Calibration (Bit-Preserving Sidecar)
            </div>
            <div className="forensic-mono text-[11px] text-[#111827]">
              RAW OSD: {lead.raw_osd_utc} &nbsp;→&nbsp;{" "}
              <span className="font-semibold text-[#0F4C81]">CAL IST: {lead.calibrated_ist}</span>{" "}
              <span className="badge-hold ml-1 rounded px-1 py-0.5 text-[10px]">
                {lead.clock_offset_sec >= 0 ? "+" : ""}
                {lead.clock_offset_sec.toFixed(1)}s drift
              </span>
            </div>
          </div>

          <div className="space-y-0.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase text-[#4B5563]">
                Clip SHA-256 Digest (FIPS 180-4)
              </span>
              <button
                type="button"
                onClick={copyHash}
                className="flex items-center gap-1 text-[11px] text-[#0F4C81] hover:underline"
              >
                {copied ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
            <div className="forensic-mono truncate rounded border border-[#D5DCE4] bg-white px-2 py-0.5 text-[11px] text-[#111827]">
              {lead.clip_sha256}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
