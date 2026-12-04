import { useEffect, useRef } from "react";
import L from "leaflet";
import { MapPin } from "lucide-react";
import type { WorkbenchBundle } from "../lib/api";

interface TrailMapPanelProps {
  gis: WorkbenchBundle["gis"];
  activeLeadId: string | null;
  onSelectEvent?: (eventId: string) => void;
}

export function TrailMapPanel({ gis, activeLeadId, onSelectEvent }: TrailMapPanelProps) {
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);

  useEffect(() => {
    if (!mapContainerRef.current) return;
    if (!mapRef.current) {
      const map = L.map(mapContainerRef.current, {
        center: [10.84, 78.71],
        zoom: 12,
        attributionControl: false,
      });

      // STRICTLY OFFLINE LOCAL TILES ONLY — ZERO EXTERNAL TILE FETCHES
      L.tileLayer("/tiles/{z}/{x}/{y}.png", {
        maxZoom: 18,
        minZoom: 1,
        errorTileUrl:
          "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIyNTYiIGhlaWdodD0iMjU2Ij48cmVjdCB3aWR0aD0iMjU2IiBoZWlnaHQ9IjI1NiIgZmlsbD0iI0VFRjJGNiIvPjxwYXRoIGQ9Ik0yNTYgMEwwIDAgMCAyNTYiIGZpbGw9Im5vbmUiIHN0cm9rZT0iI0Q1RENFNCIgc3Ryb2tlLXdpZHRoPSIxIi8+PC9zdmc+",
      }).addTo(map);

      mapRef.current = map;
    }

    const map = mapRef.current;
    // Clear existing vector layers
    map.eachLayer((layer) => {
      if (layer instanceof L.Polyline || layer instanceof L.CircleMarker) {
        map.removeLayer(layer);
      }
    });

    const pts = gis.timeline.filter((e) => e.latitude && e.longitude);
    if (pts.length > 0) {
      const latLngs: L.LatLngExpression[] = pts.map((p) => [p.latitude, p.longitude]);
      if (latLngs.length >= 2) {
        L.polyline(latLngs, { color: "#0F4C81", weight: 3, dashArray: "6 4" }).addTo(map);
      }
      pts.forEach((p, idx) => {
        const isSelected = p.event_id === activeLeadId;
        const color = p.event_type === "toll_plaza" ? "#166534" : isSelected ? "#92400E" : "#0F4C81";
        L.circleMarker([p.latitude, p.longitude], {
          radius: isSelected ? 8 : 6,
          color,
          fillColor: color,
          fillOpacity: 0.85,
          weight: 2,
        })
          .bindTooltip(`${idx + 1}. ${p.label} · ${p.calibrated_ist}`)
          .on("click", () => onSelectEvent?.(p.event_id))
          .addTo(map);
      });
      map.fitBounds(L.latLngBounds(latLngs), { padding: [24, 24], maxZoom: 14 });
    }
  }, [gis, activeLeadId, onSelectEvent]);

  return (
    <div className="forensic-card flex h-full flex-col overflow-hidden">
      <div className="flex items-center justify-between border-b border-[#D5DCE4] bg-[#F8FAFC] px-3 py-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-[#111827]">
          <MapPin className="h-3.5 w-3.5 text-[#0F4C81]" />
          <span>Offline GIS Trail (Local Tiles)</span>
        </div>
        <div className="forensic-mono text-[11px] text-[#4B5563]">
          {gis.summary.total_distance_km} km · {gis.summary.dwell_minutes} min
        </div>
      </div>

      <div ref={mapContainerRef} className="h-56 w-full border-b border-[#D5DCE4]" />

      <div className="flex-1 overflow-auto p-2.5">
        <div className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-[#4B5563]">
          Calibrated Chronological IST Timeline
        </div>
        <div className="space-y-1.5">
          {gis.timeline.map((ev, idx) => (
            <button
              key={ev.event_id}
              type="button"
              onClick={() => onSelectEvent?.(ev.event_id)}
              className={`w-full rounded border px-2.5 py-1.5 text-left text-xs ${
                ev.event_id === activeLeadId
                  ? "border-[#0F4C81] bg-[#F8FAFC]"
                  : "border-[#D5DCE4] bg-white hover:bg-[#F8FAFC]"
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[#111827]">
                  {idx + 1}. {ev.label}
                </span>
                <span className="forensic-mono text-[10px] text-[#0F4C81]">{ev.calibrated_ist}</span>
              </div>
              <div className="mt-0.5 flex items-center justify-between text-[11px] text-[#4B5563]">
                <span className="forensic-mono">
                  {ev.plate_text ? `PLATE: ${ev.plate_text}` : ev.event_type}
                </span>
                <span className="forensic-mono">
                  {ev.clock_offset_sec !== 0
                    ? `DRIFT ${ev.clock_offset_sec > 0 ? "+" : ""}${ev.clock_offset_sec.toFixed(1)}s`
                    : "UTC ANCHOR"}
                </span>
              </div>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
