import { useState } from "react";
import { FolderOpen, Play, ShieldCheck } from "lucide-react";
import { api, type OfficerSession } from "../lib/api";

interface IngestWizardPageProps {
  session: OfficerSession;
  onCaseReady: (caseId: string) => void;
  onLogout: () => void;
}

export function IngestWizardPage({ session, onCaseReady, onLogout }: IngestWizardPageProps) {
  const [loadingSynthetic, setLoadingSynthetic] = useState(false);
  const [error, setError] = useState("");
  const [queryText, setQueryText] = useState(
    "நீல நிற சட்டை மற்றும் மஞ்சள் பை அணிந்த நபர் TN 45 BX 7821 வெள்ளை காரில் தப்பிச் சென்றார்"
  );

  const handleLoadSynthetic = async () => {
    setError("");
    setLoadingSynthetic(true);
    try {
      const res = await api.loadSyntheticDemo(session.access_token);
      onCaseReady(res.case.case_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run synthetic pack");
    } finally {
      setLoadingSynthetic(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#F4F6F8]">
      <header className="flex items-center justify-between border-b border-[#D5DCE4] bg-white px-5 py-3">
        <div className="flex items-center gap-2.5">
          <ShieldCheck className="h-5 w-5 text-[#0F4C81]" />
          <span className="text-sm font-semibold text-[#111827]">
            VIYUGAM AI — Read-Only Evidence Ingest Wizard
          </span>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <span className="forensic-mono text-[#4B5563]">
            {session.officer.fir_number} · {session.officer.badge_id}
          </span>
          <button
            type="button"
            onClick={onLogout}
            className="rounded border border-[#D5DCE4] bg-white px-2.5 py-1 text-xs text-[#4B5563] hover:bg-[#F4F6F8]"
          >
            Lock Session
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-3xl space-y-4 p-6">
        <div className="forensic-card p-5">
          <div className="flex items-start justify-between gap-4">
            <div>
              <span className="badge-hold rounded px-2 py-0.5 text-[11px] font-semibold">
                [SYNTHETIC DEMO] ZERO REAL POLICE DATA
              </span>
              <h2 className="mt-2 text-base font-semibold text-[#111827]">
                Run Verified 8-Stage Synthetic Corridor Pack
              </h2>
              <p className="mt-1 text-xs text-[#4B5563]">
                Loads 4 watermarked synthetic DVR/ANPR clips with injected +862.0 s clock drift, 1 synthetic suspect reference portrait, Tamil→English investigative query, getaway plate <span className="forensic-mono font-semibold text-[#111827]">TN 45 BX 7821</span>, and matching offline ANPR/FASTag CSVs (5.9 km corridor leg).
              </p>
            </div>
          </div>

          <div className="mt-4 rounded border border-[#D5DCE4] bg-[#F8FAFC] p-3">
            <label className="mb-1 block text-[11px] font-semibold uppercase text-[#4B5563]">
              Bilingual Investigative Query (Tamil / English)
            </label>
            <textarea
              rows={2}
              value={queryText}
              onChange={(e) => setQueryText(e.target.value)}
              className="w-full rounded border border-[#D5DCE4] bg-white p-2 text-xs text-[#111827]"
            />
          </div>

          {error && <div className="badge-rejected mt-3 rounded px-3 py-2 text-xs">{error}</div>}

          <div className="mt-4 flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs text-[#4B5563]">
              <FolderOpen className="h-4 w-4" />
              <span>Write-blocked read-only mount · SHA-256 + RFC 6962 Merkle lock at frame 0</span>
            </div>
            <button
              type="button"
              disabled={loadingSynthetic}
              onClick={handleLoadSynthetic}
              className="flex items-center gap-2 rounded bg-[#1E293B] px-4 py-2 text-xs font-semibold text-white hover:bg-[#0F4C81] disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {loadingSynthetic ? "Running 8-Stage Pipeline…" : "Ingest & Run Synthetic Pack"}
            </button>
          </div>
        </div>
      </main>
    </div>
  );
}
