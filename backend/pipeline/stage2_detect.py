"""Stage 2 — Keyframe sampler (1 FPS CPU / 2 FPS GPU) and swappable YOLOv8 ONNX/OpenVINO detection."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.config import compute_profile
from backend.engines.detector_interface import Detection, ObjectDetector, build_detector


@dataclass
class FrameDetections:
    """Detections extracted from a single sampled video keyframe."""

    clip_id: str
    camera_id: str
    frame_index: int
    timestamp_sec: float
    frame_bgr: np.ndarray
    detections: list[Detection] = field(default_factory=list)


def sample_and_detect_clip(
    clip: dict[str, Any],
    detector: ObjectDetector | None = None,
    sample_fps: float | None = None,
) -> list[FrameDetections]:
    """Sample keyframes from a read-only video clip and run object detection."""
    active_detector = detector or build_detector()
    target_fps = sample_fps or compute_profile.keyframe_fps
    path = Path(clip["file_path"])
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"Unable to open evidence clip read-only: {path}")

    native_fps = float(cap.get(cv2.CAP_PROP_FPS) or clip.get("fps") or 5.0)
    stride = max(1, int(round(native_fps / max(target_fps, 0.25))))

    results: list[FrameDetections] = []
    frame_idx = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if frame_idx % stride == 0:
                dets = active_detector.detect(frame)
                results.append(
                    FrameDetections(
                        clip_id=clip["clip_id"],
                        camera_id=clip["camera_id"],
                        frame_index=frame_idx,
                        timestamp_sec=round(frame_idx / native_fps, 3),
                        frame_bgr=frame,
                        detections=dets,
                    )
                )
            frame_idx += 1
    finally:
        cap.release()

    return results


def run_stage2_detect(
    clips: list[dict[str, Any]],
    detector: ObjectDetector | None = None,
    sample_fps: float | None = None,
) -> dict[str, Any]:
    """Run Stage 2 detection across all ingested clips in a case."""
    active_detector = detector or build_detector()
    per_clip: dict[str, list[FrameDetections]] = {}
    total_frames = 0
    total_detections = 0

    for clip in clips:
        frames = sample_and_detect_clip(clip, detector=active_detector, sample_fps=sample_fps)
        per_clip[clip["clip_id"]] = frames
        total_frames += len(frames)
        total_detections += sum(len(f.detections) for f in frames)

    return {
        "engine": active_detector.engine_name,
        "sample_fps": sample_fps or compute_profile.keyframe_fps,
        "total_keyframes": total_frames,
        "total_detections": total_detections,
        "per_clip_frames": per_clip,
    }
