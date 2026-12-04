"""Stage 7 — Calibrated Global IST Timeline, Offline GeoJSON Route Polyline & Speed Anomaly Flags."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

from backend.config import settings

IST_TZ = timezone(timedelta(hours=5, minutes=30))


def utc_to_calibrated_ist(raw_osd_utc: str, offset_sec: float, add_sec: float = 0.0) -> str:
    """Convert a raw DVR OSD timestamp to calibrated IST (UTC+05:30) by subtracting drift offset."""
    raw_dt = datetime.fromisoformat(raw_osd_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
    true_utc = raw_dt - timedelta(seconds=offset_sec) + timedelta(seconds=add_sec)
    ist_dt = true_utc.astimezone(IST_TZ)
    return ist_dt.strftime("%Y-%m-%d %H:%M:%S IST")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS-84 coordinates in kilometers."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _parse_ist(ist_str: str) -> datetime:
    cleaned = ist_str.replace(" IST", "").strip()
    return datetime.strptime(cleaned, "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST_TZ)


def build_gis_trail(
    leads: list[dict[str, Any]],
    handoff_links: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build synchronized chronological IST timeline, GeoJSON route polyline, dwell & speed flags."""
    events: list[dict[str, Any]] = []

    for lead in leads:
        if lead.get("latitude") is None or lead.get("longitude") is None:
            continue
        events.append(
            {
                "event_id": lead["lead_id"],
                "event_type": lead["lead_type"],
                "label": f"{lead['camera_id']} ({lead['lead_type']})",
                "camera_id": lead["camera_id"],
                "raw_osd_utc": lead["raw_osd_utc"],
                "calibrated_ist": lead["calibrated_ist"],
                "clock_offset_sec": lead.get("clock_offset_sec", 0.0),
                "confidence": lead["fused_confidence"],
                "adjudication_status": lead["adjudication_status"],
                "plate_text": lead.get("plate_text"),
                "latitude": float(lead["latitude"]),
                "longitude": float(lead["longitude"]),
            }
        )

    # Append FASTag toll plaza crossings from handoff links
    seen_txns: set[str] = set()
    for link in handoff_links:
        for txn in link.get("fastag_matches", []):
            txn_id = txn.get("txn_id", "")
            if txn_id in seen_txns:
                continue
            seen_txns.add(txn_id)
            lat = txn.get("latitude")
            lon = txn.get("longitude")
            if lat is None or lon is None:
                continue
            ist_str = utc_to_calibrated_ist(txn["timestamp_utc"], offset_sec=0.0)
            events.append(
                {
                    "event_id": txn_id,
                    "event_type": "toll_plaza",
                    "label": txn.get("plaza_name", txn.get("plaza_id", "FASTag Plaza")),
                    "camera_id": txn.get("plaza_id", "FASTAG"),
                    "raw_osd_utc": txn["timestamp_utc"],
                    "calibrated_ist": ist_str,
                    "clock_offset_sec": 0.0,
                    "confidence": link["handoff_confidence"],
                    "adjudication_status": "ACCEPTED",
                    "plate_text": txn.get("plate_number"),
                    "latitude": float(lat),
                    "longitude": float(lon),
                }
            )

    events.sort(key=lambda e: e["calibrated_ist"])

    # Compute leg distances, implied speeds, impossible-speed anomalies, and total dwell window
    legs: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    total_distance_km = 0.0

    for i in range(1, len(events)):
        prev_ev, curr_ev = events[i - 1], events[i]
        dist_km = round(
            haversine_km(
                prev_ev["latitude"], prev_ev["longitude"], curr_ev["latitude"], curr_ev["longitude"]
            ),
            2,
        )
        dt_sec = max(1.0, (_parse_ist(curr_ev["calibrated_ist"]) - _parse_ist(prev_ev["calibrated_ist"])).total_seconds())
        speed_kmh = round(dist_km / (dt_sec / 3600.0), 2)
        is_anomaly = speed_kmh > settings.max_plausible_speed_kmh
        total_distance_km += dist_km

        leg = {
            "from_id": prev_ev["event_id"],
            "to_id": curr_ev["event_id"],
            "from_label": prev_ev["label"],
            "to_label": curr_ev["label"],
            "distance_km": dist_km,
            "elapsed_sec": round(dt_sec, 1),
            "implied_speed_kmh": speed_kmh,
            "impossible_speed_anomaly": is_anomaly,
        }
        legs.append(leg)
        if is_anomaly:
            anomalies.append(leg)

    dwell_minutes = 0.0
    if len(events) >= 2:
        span_sec = (_parse_ist(events[-1]["calibrated_ist"]) - _parse_ist(events[0]["calibrated_ist"])).total_seconds()
        dwell_minutes = round(max(0.0, span_sec) / 60.0, 2)

    features: list[dict[str, Any]] = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [ev["longitude"], ev["latitude"]]},
            "properties": ev,
        }
        for ev in events
    ]
    if len(events) >= 2:
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[ev["longitude"], ev["latitude"]] for ev in events],
                },
                "properties": {
                    "feature_role": "reconstructed_route",
                    "total_distance_km": round(total_distance_km, 2),
                    "dwell_minutes": dwell_minutes,
                    "anomaly_count": len(anomalies),
                },
            }
        )

    return {
        "geojson": {"type": "FeatureCollection", "features": features},
        "timeline": events,
        "legs": legs,
        "anomalies": anomalies,
        "summary": {
            "point_count": len(events),
            "total_distance_km": round(total_distance_km, 2),
            "dwell_minutes": dwell_minutes,
            "anomaly_count": len(anomalies),
        },
    }
