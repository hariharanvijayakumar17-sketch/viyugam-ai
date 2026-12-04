import { useEffect, useState } from "react";
import { AlertTriangle, Check, Flag, X } from "lucide-react";
import type { CandidateLead } from "../lib/api";

interface AdjudicationDockProps {
  lead: CandidateLead | null;
  onAdjudicate: (status: "ACCEPTED" | "FLAGGED" | "REJECTED", note: string) => Promise<void>;
  onPrev: () => void;
  onNext: () => void;
  onToggleBbox: () => void;
  submitting: boolean;
}

export function AdjudicationDock({
  lead,
  onAdjudicate,
  onPrev,
  onNext,
  onToggleBbox,
  submitting,
}: AdjudicationDockProps) {
  const [note, setNote] = useState("");

  useEffect(() => {
    setNote(lead?.adjudication_note || "");
  }, [lead?.lead_id]);

  // Ergonomic forensic keyboard shortcuts: A / F / R / J / K / B
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || !lead || submitting) return;
      const key = e.key.toLowerCase();
      if (key === "a") onAdjudicate("ACCEPTED", note);
      else if (key === "f") onAdjudicate("FLAGGED", note);
      else if (key === "r") onAdjudicate("REJECTED", note);
      else if (key === "j") onNext();
      else if (key === "k") onPrev();
      else if (key === "b") onToggleBbox();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [lead, note, submitting, onAdjudicate, onNext, onPrev, onToggleBbox]);

  if (!lead) return null;

  const isHold = lead.fused_confidence < 0.9;

  return (
    <div className="forensic-card p-3">
      {isHold && (
        <div className="badge-hold mb-3 flex items-center gap-2 rounded px-3 py-2 text-xs">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>
            <strong>MANDATORY OFFICER GATE (&lt; 0.90):</strong> Fused score{" "}
            <span className="forensic-mono font-semibold">{lead.fused_confidence.toFixed(4)}</span>{" "}
            is below 0.90. Inspect raw frame (press <kbd className="forensic-mono font-semibold">B</kbd>) and adjudicate before dossier inclusion.
          </span>
        </div>
      )}

      <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
        <input
          type="text"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Officer adjudication note (recorded in hash-chained audit log)…"
          className="flex-1 rounded border border-[#D5DCE4] bg-white px-3 py-1.5 text-xs text-[#111827] focus:border-[#0F4C81] focus:outline-none"
        />

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={submitting}
            onClick={() => onAdjudicate("ACCEPTED", note)}
            className="flex items-center gap-1.5 rounded border border-[#166534] bg-[#DCFCE7] px-3 py-1.5 text-xs font-semibold text-[#166534] hover:bg-[#BBF7D0] disabled:opacity-50"
          >
            <Check className="h-3.5 w-3.5" />
            Accept (A)
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={() => onAdjudicate("FLAGGED", note)}
            className="flex items-center gap-1.5 rounded border border-[#92400E] bg-[#FEF3C7] px-3 py-1.5 text-xs font-semibold text-[#92400E] hover:bg-[#FDE68A] disabled:opacity-50"
          >
            <Flag className="h-3.5 w-3.5" />
            Flag (F)
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={() => onAdjudicate("REJECTED", note)}
            className="flex items-center gap-1.5 rounded border border-[#991B1B] bg-[#FEE2E2] px-3 py-1.5 text-xs font-semibold text-[#991B1B] hover:bg-[#FECACA] disabled:opacity-50"
          >
            <X className="h-3.5 w-3.5" />
            Reject (R)
          </button>
        </div>
      </div>

      <div className="mt-2 flex items-center justify-between text-[11px] text-[#4B5563]">
        <span>
          Shortcuts: <span className="forensic-mono">A</span> Accept ·{" "}
          <span className="forensic-mono">F</span> Flag ·{" "}
          <span className="forensic-mono">R</span> Reject ·{" "}
          <span className="forensic-mono">J/K</span> Next/Prev ·{" "}
          <span className="forensic-mono">B</span> Raw Frame Toggle
        </span>
        <span className="forensic-mono">
          STATUS: <strong>{lead.adjudication_status}</strong>
        </span>
      </div>
    </div>
  );
}
