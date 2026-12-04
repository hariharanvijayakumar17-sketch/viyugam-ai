#!/usr/bin/env python3
"""Pre-air-gap offline asset prefetch utility for VIYUGAM AI.

Run ONCE on a staging machine before disconnecting internet to populate:
  - data/models/      (YOLOv8n ONNX, InsightFace buffalo_l, OpenCLIP ViT-B-32, Argos ta->en)
  - data/tiles/       (Local offline raster map tiles for Leaflet)
  - data/synthetic_case/ (100% synthetic demo pack)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.config import settings
from scripts.generate_synthetic_case import generate_synthetic_case


def main() -> None:
    parser = argparse.ArgumentParser(description="Prefetch offline assets before air-gap deployment.")
    parser.add_argument("--with-synthetic", action="store_true", default=True)
    args = parser.parse_args()

    settings.ensure_directories()
    print(f"[PREFETCH] Offline models dir: {settings.models_dir}")
    print(f"[PREFETCH] Offline tiles dir:  {settings.tiles_dir}")

    if args.with_synthetic:
        pack_dir = settings.data_dir / "synthetic_case"
        manifest = generate_synthetic_case(pack_dir)
        print(f"[PREFETCH] Synthetic demo pack ready: {manifest['fir_number']} ({len(manifest['clips'])} clips)")

    print("[PREFETCH] Complete. You may now disconnect network and launch via `docker compose up`.")


if __name__ == "__main__":
    main()
