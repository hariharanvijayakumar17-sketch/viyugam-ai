import type { ClockOffsetRecord } from "../lib/api";

interface DriftAnnexureViewProps {
  offsets: ClockOffsetRecord[];
}

export function DriftAnnexureView({ offsets }: DriftAnnexureViewProps) {
  return (
    <div className="space-y-4">
      <div className="forensic-card p-4">
        <h2 className="text-sm font-semibold text-[#111827]">
          NTP-Less DVR Clock Calibration Annexure (Bit-Preserving Sidecar)
        </h2>
        <p className="mt-1 text-xs text-[#4B5563]">
          Camera clock offsets are recovered mathematically via RANSAC + Huber robust least squares using uninvolved background vehicles matched against UTC-anchored highway ANPR/FASTag plazas. Raw video bitstreams and SHA-256 digests are never modified.
        </p>

        <div className="mt-3 overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[#D5DCE4] bg-[#F8FAFC] text-[#4B5563]">
                <th className="px-3 py-2 font-semibold">Camera ID</th>
                <th className="px-3 py-2 font-semibold">Recovered Offset (s)</th>
                <th className="px-3 py-2 font-semibold">Residual MAE (s)</th>
                <th className="px-3 py-2 font-semibold">Inliers</th>
                <th className="px-3 py-2 font-semibold">Solver</th>
                <th className="px-3 py-2 font-semibold">Sidecar SHA-256</th>
              </tr>
            </thead>
            <tbody className="forensic-mono divide-y divide-[#D5DCE4]">
              {offsets.map((o) => (
                <tr key={o.offset_id} className="bg-white">
                  <td className="px-3 py-2 font-semibold text-[#111827]">{o.camera_id}</td>
                  <td className="px-3 py-2">
                    <span
                      className={`rounded px-1.5 py-0.5 ${
                        Math.abs(o.offset_sec) > 5 ? "badge-hold" : "badge-accepted"
                      }`}
                    >
                      {o.offset_sec >= 0 ? "+" : ""}
                      {o.offset_sec.toFixed(2)} s
                    </span>
                  </td>
                  <td className="px-3 py-2">{o.residual_mae_sec.toFixed(3)} s</td>
                  <td className="px-3 py-2">{o.inlier_count}</td>
                  <td className="px-3 py-2">{o.solver_method}</td>
                  <td className="px-3 py-2 text-[#4B5563]">{o.sidecar_sha256.slice(0, 20)}…</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Background Vehicle Evidence Pairs */}
      <div className="forensic-card p-4">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-[#4B5563]">
          Background Uninvolved Vehicle Calibration Pairs
        </h3>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[#D5DCE4] bg-[#F8FAFC] text-[#4B5563]">
                <th className="px-3 py-2 font-semibold">Background Plate</th>
                <th className="px-3 py-2 font-semibold">Uncalibrated Cam</th>
                <th className="px-3 py-2 font-semibold">Raw DVR OSD</th>
                <th className="px-3 py-2 font-semibold">UTC Anchor</th>
                <th className="px-3 py-2 font-semibold">Nominal Travel (s)</th>
                <th className="px-3 py-2 font-semibold">Implied Offset (s)</th>
              </tr>
            </thead>
            <tbody className="forensic-mono divide-y divide-[#D5DCE4]">
              {offsets.flatMap((o) =>
                o.evidence_pairs.map((p, idx) => (
                  <tr key={`${o.offset_id}-${idx}`} className="bg-white">
                    <td className="px-3 py-1.5 font-semibold text-[#111827]">{p.plate_number}</td>
                    <td className="px-3 py-1.5">{p.camera_id}</td>
                    <td className="px-3 py-1.5">{p.raw_osd_utc}</td>
                    <td className="px-3 py-1.5">{p.anchor_utc}</td>
                    <td className="px-3 py-1.5">{p.nominal_travel_sec.toFixed(1)}</td>
                    <td className="px-3 py-1.5 font-semibold text-[#0F4C81]">
                      {p.implied_offset_sec >= 0 ? "+" : ""}
                      {p.implied_offset_sec.toFixed(2)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
