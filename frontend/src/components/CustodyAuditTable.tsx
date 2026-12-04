import { useMemo, useState } from "react";
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  type SortingState,
  useReactTable,
} from "@tanstack/react-table";
import { ArrowUpDown, ShieldCheck, ShieldAlert } from "lucide-react";
import type { AuditEvent, MediaClip } from "../lib/api";

interface CustodyAuditTableProps {
  clips: MediaClip[];
  merkleRoot?: string;
  auditEvents: AuditEvent[];
  chainVerified: boolean;
}

const auditCol = createColumnHelper<AuditEvent>();

export function CustodyAuditTable({
  clips,
  merkleRoot,
  auditEvents,
  chainVerified,
}: CustodyAuditTableProps) {
  const [sorting, setSorting] = useState<SortingState>([]);

  const columns = useMemo(
    () => [
      auditCol.accessor("audit_id", { header: "ID" }),
      auditCol.accessor("timestamp_utc", { header: "Timestamp (UTC)" }),
      auditCol.accessor("badge_id", { header: "Officer Badge" }),
      auditCol.accessor("role", { header: "Role" }),
      auditCol.accessor("action", { header: "Action" }),
      auditCol.accessor("target_id", { header: "Target" }),
      auditCol.accessor("entry_hash", {
        header: "Chain Entry SHA-256",
        cell: (info) => `${info.getValue().slice(0, 20)}…`,
      }),
    ],
    []
  );

  const table = useReactTable({
    data: auditEvents,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  return (
    <div className="space-y-4">
      <div className="forensic-card p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-[#111827]">
              Cryptographic Evidence Inventory (SHA-256 &amp; RFC 6962 Merkle)
            </h2>
            {merkleRoot && (
              <div className="forensic-mono mt-1 text-xs text-[#0F4C81]">
                CASE MERKLE ROOT: {merkleRoot}
              </div>
            )}
          </div>
          <div
            className={`flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-semibold ${
              chainVerified ? "badge-accepted" : "badge-rejected"
            }`}
          >
            {chainVerified ? <ShieldCheck className="h-4 w-4" /> : <ShieldAlert className="h-4 w-4" />}
            {chainVerified ? "AUDIT HASH CHAIN VERIFIED" : "AUDIT CHAIN TAMPER ALERT"}
          </div>
        </div>

        <div className="mt-3 overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[#D5DCE4] bg-[#F8FAFC] text-[#4B5563]">
                <th className="px-3 py-2 font-semibold">Leaf</th>
                <th className="px-3 py-2 font-semibold">Camera</th>
                <th className="px-3 py-2 font-semibold">File Name</th>
                <th className="px-3 py-2 font-semibold">Size (Bytes)</th>
                <th className="px-3 py-2 font-semibold">SHA-256 Digest</th>
              </tr>
            </thead>
            <tbody className="forensic-mono divide-y divide-[#D5DCE4]">
              {clips.map((c) => (
                <tr key={c.clip_id} className="bg-white">
                  <td className="px-3 py-2">#{c.merkle_leaf_index}</td>
                  <td className="px-3 py-2 font-semibold text-[#111827]">{c.camera_id}</td>
                  <td className="px-3 py-2">{c.file_name}</td>
                  <td className="px-3 py-2">{c.file_size_bytes.toLocaleString()}</td>
                  <td className="px-3 py-2 text-[#111827]">{c.sha256_digest}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Sortable TanStack Audit Log Table */}
      <div className="forensic-card p-4">
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[#4B5563]">
          Append-Only Officer Adjudication Audit Log (Sortable)
        </h3>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              {table.getHeaderGroups().map((hg) => (
                <tr key={hg.id} className="border-b border-[#D5DCE4] bg-[#F8FAFC] text-[#4B5563]">
                  {hg.headers.map((header) => (
                    <th
                      key={header.id}
                      onClick={header.column.getToggleSortingHandler()}
                      className="cursor-pointer select-none px-3 py-2 font-semibold hover:text-[#111827]"
                    >
                      <div className="flex items-center gap-1">
                        {flexRender(header.column.columnDef.header, header.getContext())}
                        <ArrowUpDown className="h-3 w-3" />
                      </div>
                    </th>
                  ))}
                </tr>
              ))}
            </thead>
            <tbody className="forensic-mono divide-y divide-[#D5DCE4]">
              {table.getRowModel().rows.map((row) => (
                <tr key={row.id} className="bg-white hover:bg-[#F8FAFC]">
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="px-3 py-1.5 text-[#111827]">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
