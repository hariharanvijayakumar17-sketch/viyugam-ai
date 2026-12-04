import { Download, Lock, LogOut, ShieldCheck } from "lucide-react";

interface TopCaseBarProps {
  firNumber: string;
  policeStation: string;
  badgeId: string;
  officerName: string;
  role: string;
  isSyntheticDemo: boolean;
  merkleRoot?: string;
  onExportDossier: () => void;
  exporting: boolean;
  onLogout: () => void;
}

export function TopCaseBar({
  firNumber,
  policeStation,
  badgeId,
  officerName,
  role,
  isSyntheticDemo,
  merkleRoot,
  onExportDossier,
  exporting,
  onLogout,
}: TopCaseBarProps) {
  return (
    <header className="w-full border-b border-[#D5DCE4] bg-white">
      {isSyntheticDemo && (
        <div className="flex items-center justify-between border-b border-[#FDE68A] bg-[#FEF3C7] px-4 py-1 text-xs font-medium text-[#92400E]">
          <span>
            [SYNTHETIC DEMO] Controlled synthetic test pack loaded — zero real police or citizen surveillance data.
          </span>
          <span className="forensic-mono">DATASET: SYNTHETIC-2026-11-25</span>
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2 border-r border-[#D5DCE4] pr-4">
            <ShieldCheck className="h-5 w-5 text-[#0F4C81]" />
            <div>
              <div className="text-sm font-semibold tracking-tight text-[#111827]">
                VIYUGAM AI <span className="font-normal text-[#4B5563]">வியூகம் AI</span>
              </div>
              <div className="text-[11px] text-[#4B5563]">Forensic Digital Evidence Workbench</div>
            </div>
          </div>

          <div className="flex items-center gap-3 text-xs">
            <div>
              <span className="text-[#4B5563]">FIR NO: </span>
              <span className="forensic-mono font-semibold text-[#111827]">{firNumber}</span>
            </div>
            <span className="text-[#D5DCE4]">|</span>
            <div className="hidden text-[#4B5563] md:block">{policeStation}</div>
            {merkleRoot && (
              <>
                <span className="hidden text-[#D5DCE4] lg:inline">|</span>
                <div className="hidden items-center gap-1 lg:flex">
                  <span className="text-[#4B5563]">MERKLE ROOT:</span>
                  <span className="forensic-mono rounded bg-[#F4F6F8] px-1.5 py-0.5 text-[11px] text-[#111827]">
                    {merkleRoot.slice(0, 14)}…{merkleRoot.slice(-8)}
                  </span>
                </div>
              </>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <div className="badge-accepted flex items-center gap-1.5 rounded px-2.5 py-1 text-[11px] font-semibold tracking-wide">
            <Lock className="h-3.5 w-3.5" />
            <span>AIR-GAPPED | OFFLINE MODE | ZERO CLOUD EGRESS</span>
          </div>

          <div className="hidden border-l border-[#D5DCE4] pl-3 text-right text-xs sm:block">
            <div className="font-medium text-[#111827]">{officerName}</div>
            <div className="forensic-mono text-[11px] text-[#4B5563]">
              {badgeId} · {role.toUpperCase()}
            </div>
          </div>

          <button
            type="button"
            onClick={onExportDossier}
            disabled={exporting}
            className="flex items-center gap-1.5 rounded bg-[#1E293B] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#0F4C81] disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" />
            {exporting ? "Exporting…" : "Export Dossier (PDF/JSON)"}
          </button>

          <button
            type="button"
            onClick={onLogout}
            title="Lock Session"
            className="rounded border border-[#D5DCE4] bg-white p-1.5 text-[#4B5563] hover:bg-[#F4F6F8] hover:text-[#111827]"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </header>
  );
}
