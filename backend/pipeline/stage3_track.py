"""Stage 3 — Clean-room ByteTrack two-stage IoU tracker & sharpest keyframe selector."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.config import settings
from backend.db.repository import ForensicRepository
from backend.engines.detector_interface import Detection
from backend.pipeline.stage2_detect import FrameDetections


def compute_iou(box_a: tuple[int, int, int, int], box_b: tuple[int, int, int, int]) -> float:
    """Compute Intersection-over-Union between two (x1, y1, x2, y2) boxes."""
    xa1, ya1, xa2, ya2 = box_a
    xb1, yb1, xb2, yb2 = box_b
    ix1, iy1 = max(xa1, xb1), max(ya1, yb1)
    ix2, iy2 = min(xa2, xb2), min(ya2, yb2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = max(1, (xa2 - xa1) * (ya2 - ya1))
    area_b = max(1, (xb2 - xb1) * (yb2 - yb1))
    return inter / float(area_a + area_b - inter)


def compute_sharpness(crop_bgr: np.ndarray) -> float:
    """Measure crop sharpness using variance of the Laplacian (higher = sharper)."""
    if crop_bgr.size == 0:
        return 0.0
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


@dataclass
class _TrackState:
    local_track_id: int
    object_class: str
    last_bbox: tuple[int, int, int, int]
    last_frame: int
    missed_frames: int = 0
    observations: list[dict[str, Any]] = field(default_factory=list)


class ByteTrackTwoStageTracker:
    """Clean-room ByteTrack-style two-stage IoU association tracker.

    Stage A associates high-confidence detections (>= high_thresh).
    Stage B associates remaining low-confidence detections (>= low_thresh) to
    unmatched tracks to preserve tracklet continuity through partial occlusions.
    """

    def __init__(
        self,
        high_thresh: float = 0.60,
        low_thresh: float = 0.25,
        iou_thresh: float = 0.20,
        max_missed: int = 4,
    ) -> None:
        self.high_thresh = high_thresh
        self.low_thresh = low_thresh
        self.iou_thresh = iou_thresh
        self.max_missed = max_missed
        self._next_id = 1
        self._active: list[_TrackState] = []
        self._finished: list[_TrackState] = []

    def _greedy_match(
        self,
        tracks: list[_TrackState],
        dets: list[Detection],
    ) -> tuple[list[tuple[int, int]], set[int], set[int]]:
        """Greedy highest-IoU bipartite matching restricted to same object_class."""
        pairs: list[tuple[float, int, int]] = []
        for ti, trk in enumerate(tracks):
            for di, det in enumerate(dets):
                if trk.object_class != det.object_class:
                    continue
                iou = compute_iou(trk.last_bbox, det.bbox)
                if iou >= self.iou_thresh:
                    pairs.append((iou, ti, di))
        pairs.sort(key=lambda x: x[0], reverse=True)

        matched: list[tuple[int, int]] = []
        used_t: set[int] = set()
        used_d: set[int] = set()
        for _, ti, di in pairs:
            if ti in used_t or di in used_d:
                continue
            matched.append((ti, di))
            used_t.add(ti)
            used_d.add(di)
        return matched, used_t, used_d

    def update(self, frame_det: FrameDetections) -> None:
        high_dets = [d for d in frame_det.detections if d.confidence >= self.high_thresh]
        low_dets = [
            d for d in frame_det.detections if self.low_thresh <= d.confidence < self.high_thresh
        ]

        # Stage A: High-confidence association
        matched_a, used_t_a, used_d_a = self._greedy_match(self._active, high_dets)
        for ti, di in matched_a:
            trk = self._active[ti]
            det = high_dets[di]
            self._append_obs(trk, frame_det, det)

        # Stage B: Low-confidence association for remaining unmatched active tracks
        remaining_tracks = [t for i, t in enumerate(self._active) if i not in used_t_a]
        matched_b, used_t_b, _ = self._greedy_match(remaining_tracks, low_dets)
        matched_rem_ids = set()
        for rti, di in matched_b:
            trk = remaining_tracks[rti]
            det = low_dets[di]
            self._append_obs(trk, frame_det, det)
            matched_rem_ids.add(trk.local_track_id)

        # Age unmatched tracks
        still_active: list[_TrackState] = []
        for i, trk in enumerate(self._active):
            if i in used_t_a or trk.local_track_id in matched_rem_ids:
                still_active.append(trk)
            else:
                trk.missed_frames += 1
                if trk.missed_frames <= self.max_missed:
                    still_active.append(trk)
                else:
                    self._finished.append(trk)
        self._active = still_active

        # Spawn new tracks from unmatched high-confidence detections
        for di, det in enumerate(high_dets):
            if di in used_d_a:
                continue
            trk = _TrackState(
                local_track_id=self._next_id,
                object_class=det.object_class,
                last_bbox=det.bbox,
                last_frame=frame_det.frame_index,
            )
            self._next_id += 1
            self._append_obs(trk, frame_det, det)
            self._active.append(trk)

    def _append_obs(self, trk: _TrackState, frame_det: FrameDetections, det: Detection) -> None:
        x1, y1, x2, y2 = det.bbox
        crop = frame_det.frame_bgr[max(0, y1) : max(0, y2), max(0, x1) : max(0, x2)]
        sharpness = compute_sharpness(crop)
        trk.last_bbox = det.bbox
        trk.last_frame = frame_det.frame_index
        trk.missed_frames = 0
        trk.observations.append(
            {
                "frame_index": frame_det.frame_index,
                "timestamp_sec": frame_det.timestamp_sec,
                "bbox": list(det.bbox),
                "confidence": round(det.confidence, 4),
                "sharpness": round(sharpness, 2),
                "frame_bgr": frame_det.frame_bgr,
                "crop_bgr": crop,
            }
        )

    def finalize(self) -> list[_TrackState]:
        return self._finished + self._active


def run_stage3_track(
    repo: ForensicRepository,
    case_id: str,
    per_clip_frames: dict[str, list[FrameDetections]],
    top_k_keyframes: int = 4,
) -> list[dict[str, Any]]:
    """Track objects per clip, select top 3-5 sharpest keyframes, save crops, persist to DB."""
    frames_dir = settings.data_dir / "cases" / case_id / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    persisted_tracklets: list[dict[str, Any]] = []

    for clip_id, frame_list in per_clip_frames.items():
        if not frame_list:
            continue
        camera_id = frame_list[0].camera_id
        tracker = ByteTrackTwoStageTracker()
        for fdet in frame_list:
            tracker.update(fdet)
        tracks = tracker.finalize()

        for trk in tracks:
            if not trk.observations:
                continue
            # Rank observations by Laplacian sharpness and select top 3-5 crops
            ranked = sorted(trk.observations, key=lambda o: o["sharpness"], reverse=True)
            selected = ranked[: max(3, min(5, top_k_keyframes))]

            keyframes_meta: list[dict[str, Any]] = []
            for rank_idx, obs in enumerate(selected):
                raw_frame_path = frames_dir / f"{clip_id}_f{obs['frame_index']:04d}.jpg"
                if not raw_frame_path.exists():
                    cv2.imwrite(str(raw_frame_path), obs["frame_bgr"])
                crop_path = (
                    frames_dir
                    / f"{clip_id}_t{trk.local_track_id:03d}_k{rank_idx}_f{obs['frame_index']:04d}.jpg"
                )
                if obs["crop_bgr"].size > 0:
                    cv2.imwrite(str(crop_path), obs["crop_bgr"])
                keyframes_meta.append(
                    {
                        "frame_index": obs["frame_index"],
                        "timestamp_sec": obs["timestamp_sec"],
                        "bbox": obs["bbox"],
                        "sharpness": obs["sharpness"],
                        "frame_image_path": str(raw_frame_path),
                        "crop_image_path": str(crop_path),
                    }
                )

            trajectory = [
                {
                    "frame_index": o["frame_index"],
                    "timestamp_sec": o["timestamp_sec"],
                    "bbox": o["bbox"],
                    "confidence": o["confidence"],
                }
                for o in trk.observations
            ]

            record = {
                "case_id": case_id,
                "clip_id": clip_id,
                "camera_id": camera_id,
                "object_class": trk.object_class,
                "local_track_id": trk.local_track_id,
                "start_frame": trk.observations[0]["frame_index"],
                "end_frame": trk.observations[-1]["frame_index"],
                "start_sec": trk.observations[0]["timestamp_sec"],
                "end_sec": trk.observations[-1]["timestamp_sec"],
                "keyframes": keyframes_meta,
                "bbox_trajectory": trajectory,
            }
            tid = repo.insert_tracklet(record)
            record["tracklet_id"] = tid
            persisted_tracklets.append(record)

    return persisted_tracklets
