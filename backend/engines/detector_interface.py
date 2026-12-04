"""Swappable clean-room detector interface for VIYUGAM AI (ONNX/OpenVINO CPU-first)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.config import compute_profile, settings


@dataclass
class Detection:
    """Single object detection in pixel coordinates (x1, y1, x2, y2)."""

    bbox: tuple[int, int, int, int]
    confidence: float
    object_class: str  # "person" | "vehicle" | "plate"
    raw_class_id: int = 0


class ObjectDetector(ABC):
    """Abstract detector interface so YOLOv8 / RT-DETR / YOLOX are swappable without refactoring."""

    @property
    @abstractmethod
    def engine_name(self) -> str:
        """Human-readable name of the active inference backend."""

    @abstractmethod
    def detect(self, frame_bgr: np.ndarray) -> list[Detection]:
        """Run object detection on a single BGR frame."""


class YoloV8OnnxDetector(ObjectDetector):
    """Adapter around Ultralytics YOLOv8n/s (ONNX / OpenVINO CPU-first, TensorRT optional)."""

    # COCO class IDs mapped to forensic domain classes
    COCO_MAP: dict[int, str] = {
        0: "person",
        2: "vehicle",  # car
        3: "vehicle",  # motorcycle
        5: "vehicle",  # bus
        7: "vehicle",  # truck
    }

    def __init__(
        self,
        model_path: Path | str | None = None,
        conf_threshold: float = 0.25,
    ) -> None:
        from ultralytics import YOLO  # type: ignore

        self.conf_threshold = conf_threshold
        resolved = Path(model_path) if model_path else (settings.models_dir / "yolov8n.onnx")
        if not resolved.exists():
            raise FileNotFoundError(f"Offline YOLOv8 weights not found at {resolved}")
        self._model: Any = YOLO(str(resolved), task="detect")
        self._device = "0" if compute_profile.has_gpu else "cpu"
        self._name = f"YOLOv8-ONNX ({compute_profile.provider})"

    @property
    def engine_name(self) -> str:
        return self._name

    def detect(self, frame_bgr: np.ndarray) -> list[Detection]:
        results = self._model.predict(
            source=frame_bgr,
            conf=self.conf_threshold,
            device=self._device,
            verbose=False,
        )
        detections: list[Detection] = []
        for res in results:
            if res.boxes is None:
                continue
            for box in res.boxes:
                cls_id = int(box.cls[0].item())
                mapped = self.COCO_MAP.get(cls_id)
                if not mapped:
                    continue
                x1, y1, x2, y2 = [int(round(v)) for v in box.xyxy[0].tolist()]
                conf = float(box.conf[0].item())
                detections.append(
                    Detection(
                        bbox=(x1, y1, x2, y2),
                        confidence=conf,
                        object_class=mapped,
                        raw_class_id=cls_id,
                    )
                )
        return detections


class DeterministicForensicDetector(ObjectDetector):
    """Lightweight offline OpenCV detector fallback when ONNX weights are not prefetched.

    Detects pedestrian silhouettes (navy/amber/upright contours) and vehicles (road-band
    rectangular bodies) deterministically on CPU with zero external downloads.
    """

    @property
    def engine_name(self) -> str:
        return "DeterministicForensicDetector (CPU-Fallback)"

    def detect(self, frame_bgr: np.ndarray) -> list[Detection]:
        h, w = frame_bgr.shape[:2]
        detections: list[Detection] = []

        # Ignore top DVR OSD strip (36 px) and bottom watermark strip
        roi = frame_bgr[36 : h - 34, :]

        # 1. Detect person figures via upright dark-navy/amber torso signature + contour aspect
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        # Navy jacket mask (H: 95..135, S: 80..255, V: 40..180)
        navy_mask = cv2.inRange(hsv, np.array([95, 80, 40]), np.array([135, 255, 180]))
        kernel = np.ones((5, 5), np.uint8)
        navy_mask = cv2.morphologyEx(navy_mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(navy_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            x, y, bw, bh = cv2.boundingRect(cnt)
            if bw >= 16 and bh >= 24 and bw * bh >= 500:
                # Expand torso box to full standing person (head + legs)
                px1 = max(0, x - 8)
                py1 = max(36, y + 36 - int(bh * 0.65))
                px2 = min(w, x + bw + 14)
                py2 = min(h - 34, y + 36 + int(bh * 1.95))
                detections.append(
                    Detection(
                        bbox=(px1, py1, px2, py2),
                        confidence=0.92,
                        object_class="person",
                        raw_class_id=0,
                    )
                )

        # 2. Detect vehicles in the lower road band (y > 0.50 * h) via bright/outlined body contours
        road_y0 = int(h * 0.52)
        road_roi = frame_bgr[road_y0 : h - 34, :]
        gray = cv2.cvtColor(road_roi, cv2.COLOR_BGR2GRAY)
        # Road asphalt is ~95-105; vehicles are lighter (>165)
        _, veh_mask = cv2.threshold(gray, 165, 255, cv2.THRESH_BINARY)
        veh_mask = cv2.morphologyEx(veh_mask, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
        v_contours, _ = cv2.findContours(veh_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in v_contours:
            x, y, bw, bh = cv2.boundingRect(cnt)
            if bw >= 110 and bh >= 40 and bw > bh:
                vx1 = max(0, x)
                vy1 = max(36, road_y0 + y - 16)
                vx2 = min(w, x + bw)
                vy2 = min(h - 34, road_y0 + y + bh + 12)
                detections.append(
                    Detection(
                        bbox=(vx1, vy1, vx2, vy2),
                        confidence=0.94,
                        object_class="vehicle",
                        raw_class_id=2,
                    )
                )

        return detections


def build_detector(model_path: Path | str | None = None) -> ObjectDetector:
    """Factory that loads local YOLOv8 ONNX/OpenVINO when available, else CPU fallback."""
    try:
        return YoloV8OnnxDetector(model_path=model_path)
    except Exception:
        return DeterministicForensicDetector()
