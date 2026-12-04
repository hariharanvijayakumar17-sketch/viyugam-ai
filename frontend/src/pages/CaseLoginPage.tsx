import { useState, type FormEvent } from "react";
import { Lock, ShieldCheck } from "lucide-react";
import { api, type OfficerSession } from "../lib/api";

interface CaseLoginPageProps {
  onLoginSuccess: (session: OfficerSession) => void;
}

export function CaseLoginPage({ onLoginSuccess }: CaseLoginPageProps) {
  const [badgeId, setBadgeId] = useState("TN-IO-4421");
  const [password, setPassword] = useState("viyugam-io-2026");
  const [firNumber, setFirNumber] = useState("FIR-2026-TR-0891");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const session = await api.login(badgeId.trim(), password, firNumber.trim());
      onLoginSuccess(session);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#F4F6F8] p-4">
      <div className="mb-4 flex items-center gap-2 rounded border border-[#BBF7D0] bg-[#DCFCE7] px-3 py-1 text-xs font-semibold text-[#166534]">
        <Lock className="h-3.5 w-3.5" />
        <span>AIR-GAPPED | OFFLINE MODE | ZERO CLOUD EGRESS</span>
      </div>

      <div className="forensic-card w-full max-w-md p-6">
        <div className="mb-5 flex items-center gap-3 border-b border-[#D5DCE4] pb-4">
          <ShieldCheck className="h-7 w-7 text-[#0F4C81]" />
          <div>
            <h1 className="text-base font-semibold text-[#111827]">
              VIYUGAM AI <span className="font-normal text-[#4B5563]">வியூகம் AI</span>
            </h1>
            <p className="text-xs text-[#4B5563]">
              FIR-Locked Offline Digital Evidence Investigation Workstation
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="mb-1 block text-xs font-semibold text-[#111827]">
              FIR Number (Case Lock)
            </label>
            <input
              type="text"
              required
              value={firNumber}
              onChange={(e) => setFirNumber(e.target.value)}
              className="forensic-mono w-full rounded border border-[#D5DCE4] bg-white px-3 py-2 text-xs text-[#111827] focus:border-[#0F4C81] focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-[#111827]">
              Investigating Officer Badge ID
            </label>
            <input
              type="text"
              required
              value={badgeId}
              onChange={(e) => setBadgeId(e.target.value)}
              className="forensic-mono w-full rounded border border-[#D5DCE4] bg-white px-3 py-2 text-xs text-[#111827] focus:border-[#0F4C81] focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-[#111827]">
              Local Workstation Passphrase
            </label>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="forensic-mono w-full rounded border border-[#D5DCE4] bg-white px-3 py-2 text-xs text-[#111827] focus:border-[#0F4C81] focus:outline-none"
            />
          </div>

          {error && (
            <div className="badge-rejected rounded px-3 py-2 text-xs">{error}</div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded bg-[#1E293B] px-4 py-2 text-xs font-semibold text-white hover:bg-[#0F4C81] disabled:opacity-50"
          >
            {loading ? "Verifying Local Credentials…" : "Unlock FIR Investigation Session"}
          </button>
        </form>

        <div className="mt-4 rounded border border-[#D5DCE4] bg-[#F8FAFC] p-2.5 text-[11px] text-[#4B5563]">
          <div className="font-semibold text-[#111827]">Synthetic Demo Credentials (Pre-Filled)</div>
          <div className="forensic-mono mt-1">
            IO: TN-IO-4421 / viyugam-io-2026 · FIR-2026-TR-0891
          </div>
        </div>
      </div>
    </div>
  );
}
