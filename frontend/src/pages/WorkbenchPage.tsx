import { useCallback, useEffect, useState } from "react";
import { api, type OfficerSession, type WorkbenchBundle } from "../lib/api";
import { TopCaseBar } from "../components/TopCaseBar";
import { PipelineStepper } from "../components/PipelineStepper";
import { EvidenceInspector } from "../components/EvidenceInspector";
import { AdjudicationDock } from "../components/AdjudicationDock";
import { TrailMapPanel } from "../components/TrailMapPanel";
import { DriftAnnexureView } from "../components/DriftAnnexureView";
import { CustodyAuditTable } from "../components/CustodyAuditTable";

interface WorkbenchPageProps {
  session: OfficerSession;
  caseId: string;
  onLogout: () => void;
}

type ActiveTab = "workbench" | "drift" | "custody";

export function WorkbenchPage({ session, caseId, onLogout }: WorkbenchPageProps) {
  const [bundle, setBundle] = useState<WorkbenchBundle | null>(null);
  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null);
  const [showBbox, setShowBbox] = useState(true);
  const [activeTab, setActiveTab] = useState<ActiveTab>("workbench");
  const [submitting, setSubmitting] = useState(false);
  const [exporting, setExporting] = useState(false);

  const loadBundle = useCallback(async () => {
    const data = await api.getWorkbench(session.access_token, caseId);
    setBundle(data);
    setSelectedLeadId((prev) => prev || data.leads[0]?.lead_id || null);
  }, [session.access_token, caseId]);

  useEffect(() => {
    loadBundle();
  }, [loadBundle]);

  if (!bundle) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F4F6F8] text-xs text-[#4B5563]">
        Loading offline forensic case ledger…
      </div>
    );
  }

  const leads = bundle.leads;
  const currentIdx = Math.max(
    0,
    leads.findIndex((l) => l.lead_id === selectedLeadId)
  );
  const activeLead = leads[currentIdx] || null;

  const handleAdjudicate = async (status: "ACCEPTED" | "FLAGGED" | "REJECTED", note: string) => {
    if (!activeLead) return;
    setSubmitting(true);
    try {
      await api.adjudicateLead(session.access_token, caseId, activeLead.lead_id, status, note);
      await loadBundle();
    } finally {
      setSubmitting(false);
    }
  };

  const handleExportDossier = async () => {
    setExporting(true);
    try {
      const res = await api.exportDossier(session.access_token, caseId);
      window.open(res.pdf_download_url, "_blank");
      await loadBundle();
    } finally {
      setExporting(false);
    }
  };

  const badgeClass = (status: string) => {
    if (status === "ACCEPTED") return "badge-accepted";
    if (status === "REJECTED") return "badge-rejected";
    return "badge-hold";
  };

  return (
    <div className="flex min-h-screen flex-col bg-[#F4F6F8]">
      <TopCaseBar
        firNumber={bundle.case.fir_number}
        policeStation={bundle.case.police_station}
        badgeId={session.officer.badge_id}
        officerName={session.officer.full_name}
        role={session.officer.role}
        isSyntheticDemo={Boolean(bundle.case.is_synthetic_demo)}
        merkleRoot={bundle.merkle?.merkle_root}
        onExportDossier={handleExportDossier}
        exporting={exporting}
        onLogout={onLogout}
      />

      <PipelineStepper stages={bundle.pipeline_stages} />

      {/* View Switcher Tabs */}
      <div className="flex items-center gap-1 border-b border-[#D5DCE4] bg-white px-4 pt-2">
        {(
          [
            ["workbench", `Investigation Workbench (${leads.length} Leads)`],
            ["drift", `Clock Calibration Annexure (${bundle.clock_offsets.length} Cams)`],
            ["custody", `Chain of Custody & Audit (${bundle.audit.events.length})`],
          ] as Array<[ActiveTab, string]>
        ).map(([tabKey, label]) => (
          <button
            key={tabKey}
            type="button"
            onClick={() => setActiveTab(tabKey)}
            className={`border-b-2 px-3 py-2 text-xs font-semibold ${
              activeTab === tabKey
                ? "border-[#0F4C81] text-[#0F4C81]"
                : "border-transparent text-[#4B5563] hover:text-[#111827]"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Main Content */}
      <main className="flex-1 p-3">
        {activeTab === "workbench" && (
          <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
            {/* Column 1: Candidate Leads Ledger */}
            <section className="forensic-card flex flex-col overflow-hidden xl:col-span-3">
              <div className="border-b border-[#D5DCE4] bg-[#F8FAFC] px-3 py-2 text-xs font-semibold text-[#111827]">
                Candidate Leads ({leads.length})
              </div>
              <div className="divide-y divide-[#D5DCE4] overflow-auto">
                {leads.map((lead) => (
                  <button
                    key={lead.lead_id}
                    type="button"
                    onClick={() => setSelectedLeadId(lead.lead_id)}
                    className={`w-full px-3 py-2.5 text-left text-xs ${
                      lead.lead_id === activeLead?.lead_id
                        ? "border-l-4 border-l-[#0F4C81] bg-[#F8FAFC]"
                        : "bg-white hover:bg-[#F8FAFC]"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-[#111827]">{lead.camera_id}</span>
                      <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${badgeClass(lead.adjudication_status)}`}>
                        {lead.adjudication_status}
                      </span>
                    </div>
                    <div className="forensic-mono mt-1 flex items-center justify-between text-[11px] text-[#4B5563]">
                      <span>SCORE: {lead.fused_confidence.toFixed(4)}</span>
                      <span>{lead.plate_text || lead.lead_type}</span>
                    </div>
                    <div className="forensic-mono mt-0.5 text-[10px] text-[#0F4C81]">
                      {lead.calibrated_ist}
                    </div>
                  </button>
                ))}
              </div>
            </section>

            {/* Column 2: Raw Frame Inspector + Mandatory Officer Adjudication Dock */}
            <section className="flex flex-col gap-3 xl:col-span-6">
              <EvidenceInspector
                lead={activeLead}
                suspectPhotoPath={bundle.case.suspect_photo_path}
                showBbox={showBbox}
                onToggleBbox={() => setShowBbox((v) => !v)}
              />
              <AdjudicationDock
                lead={activeLead}
                onAdjudicate={handleAdjudicate}
                onPrev={() => setSelectedLeadId(leads[Math.max(0, currentIdx - 1)]?.lead_id || null)}
                onNext={() =>
                  setSelectedLeadId(leads[Math.min(leads.length - 1, currentIdx + 1)]?.lead_id || null)
                }
                onToggleBbox={() => setShowBbox((v) => !v)}
                submitting={submitting}
              />
            </section>

            {/* Column 3: Offline GIS Trail & Chronological IST Timeline */}
            <section className="xl:col-span-3">
              <TrailMapPanel
                gis={bundle.gis}
                activeLeadId={activeLead?.lead_id || null}
                onSelectEvent={(id) => {
                  if (leads.some((l) => l.lead_id === id)) setSelectedLeadId(id);
                }}
              />
            </section>
          </div>
        )}

        {activeTab === "drift" && <DriftAnnexureView offsets={bundle.clock_offsets} />}
        {activeTab === "custody" && (
          <CustodyAuditTable
            clips={bundle.clips}
            merkleRoot={bundle.merkle?.merkle_root}
            auditEvents={bundle.audit.events}
            chainVerified={bundle.audit.chain_verified}
          />
        )}
      </main>
    </div>
  );
}
