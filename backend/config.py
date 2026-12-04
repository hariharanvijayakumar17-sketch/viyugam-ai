"""Configuration, hardware auto-detection, and air-gap guardrails for VIYUGAM AI."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


INDIAN_PLATE_REGEX = re.compile(r"^[A-Z]{2}\s?\d{2}\s?[A-Z]{1,2}\s?\d{4}$")


@dataclass(frozen=True)
class ComputeProfile:
    """Detected local compute capability for offline inference scheduling."""

    device: str  # "cuda" | "openvino" | "cpu"
    provider: str  # "CUDAExecutionProvider" | "OpenVINOExecutionProvider" | "CPUExecutionProvider"
    keyframe_fps: float  # 2.0 on GPU, 1.0 on CPU
    cpu_count: int
    has_gpu: bool


def detect_compute_profile() -> ComputeProfile:
    """Auto-detect local GPU / OpenVINO / CPU execution profile without network access."""
    cpu_count = os.cpu_count() or 2

    # Check ONNX Runtime providers first (lightweight, air-gapped)
    try:
        import onnxruntime as ort  # type: ignore

        providers = ort.get_available_providers()
        if "CUDAExecutionProvider" in providers or "TensorrtExecutionProvider" in providers:
            return ComputeProfile(
                device="cuda",
                provider="CUDAExecutionProvider",
                keyframe_fps=2.0,
                cpu_count=cpu_count,
                has_gpu=True,
            )
        if "OpenVINOExecutionProvider" in providers:
            return ComputeProfile(
                device="openvino",
                provider="OpenVINOExecutionProvider",
                keyframe_fps=1.0,
                cpu_count=cpu_count,
                has_gpu=False,
            )
    except Exception:
        pass

    # Fallback check for PyTorch CUDA
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            return ComputeProfile(
                device="cuda",
                provider="CUDAExecutionProvider",
                keyframe_fps=2.0,
                cpu_count=cpu_count,
                has_gpu=True,
            )
    except Exception:
        pass

    return ComputeProfile(
        device="cpu",
        provider="CPUExecutionProvider",
        keyframe_fps=1.0,
        cpu_count=cpu_count,
        has_gpu=False,
    )


class ViyugamSettings(BaseSettings):
    """Offline workstation settings loaded from environment or local defaults."""

    model_config = SettingsConfigDict(env_prefix="VIYUGAM_", extra="ignore")

    # Air-gap enforcement
    air_gapped_mode: bool = True
    zero_cloud_egress: bool = True

    # Paths
    workspace_root: Path = Path(__file__).resolve().parent.parent
    data_dir: Path = Path(__file__).resolve().parent.parent / "data"
    models_dir: Path = Path(__file__).resolve().parent.parent / "data" / "models"
    tiles_dir: Path = Path(__file__).resolve().parent.parent / "data" / "tiles"
    dossiers_dir: Path = Path(__file__).resolve().parent.parent / "data" / "dossiers"
    db_path: Path = Path(__file__).resolve().parent.parent / "data" / "viyugam_ledger.db"

    # Forensic Pipeline Thresholds
    human_gate_threshold: float = 0.90  # Mandatory officer review gate (<0.90 -> HOLD)
    handoff_dwell_window_sec: float = 30.0  # Person->Vehicle boarding window
    handoff_proximity_px: float = 160.0  # Max spatial proximity for boarding association
    max_plausible_speed_kmh: float = 140.0  # Impossible-speed anomaly flag threshold
    min_face_size_px: int = 32
    min_face_sharpness: float = 35.0  # Laplacian variance quality gate
    max_face_yaw_deg: float = 40.0

    # Local offline session signing key (override via VIYUGAM_SESSION_SECRET in deployment)
    session_secret: str = "viyugam-offline-airgap-session-key-change-on-deploy"
    session_ttl_minutes: int = 480  # 8-hour shift

    def ensure_directories(self) -> None:
        """Create local runtime directories if they do not exist."""
        for directory in (self.data_dir, self.models_dir, self.tiles_dir, self.dossiers_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)


settings = ViyugamSettings()
compute_profile = detect_compute_profile()
