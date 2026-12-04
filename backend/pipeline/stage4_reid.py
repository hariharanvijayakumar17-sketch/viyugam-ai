"""Stage 4 — Multimodal Suspect Re-ID: ArcFace (Face) + OpenCLIP (Body & Bilingual Text)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.config import settings
from backend.services.translator import OfflineQueryTranslator


@dataclass
class FaceQualityReport:
    """Pre-match biometric quality gate (blur, minimum face size, yaw)."""

    passed: bool
    width_px: int
    height_px: int
    sharpness: float
    estimated_yaw_deg: float
    reason: str = "OK"


@dataclass
class ReIDScoreResult:
    """Calibrated multimodal similarity breakdown for a person tracklet."""

    tracklet_id: str
    face_score: float
    face_quality_passed: bool
    body_score: float
    text_score: float
    fused_confidence: float
    best_keyframe: dict[str, Any]
    engine_summary: str


def _cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    na = float(np.linalg.norm(vec_a))
    nb = float(np.linalg.norm(vec_b))
    if na < 1e-8 or nb < 1e-8:
        return 0.0
    sim = float(np.dot(vec_a, vec_b) / (na * nb))
    return max(0.0, min(1.0, (sim + 1.0) / 2.0 if sim < 0 else sim))


def assess_face_quality(face_crop_bgr: np.ndarray, yaw_deg: float = 0.0) -> FaceQualityReport:
    """Enforce blur, minimum size, and yaw gate before ArcFace comparison."""
    if face_crop_bgr is None or face_crop_bgr.size == 0:
        return FaceQualityReport(False, 0, 0, 0.0, yaw_deg, "Empty face crop")
    h, w = face_crop_bgr.shape[:2]
    gray = cv2.cvtColor(face_crop_bgr, cv2.COLOR_BGR2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    if min(w, h) < settings.min_face_size_px:
        return FaceQualityReport(False, w, h, sharpness, yaw_deg, f"Face too small ({w}x{h}px)")
    if sharpness < settings.min_face_sharpness:
        return FaceQualityReport(False, w, h, sharpness, yaw_deg, f"Face too blurry (var={sharpness:.1f})")
    if abs(yaw_deg) > settings.max_face_yaw_deg:
        return FaceQualityReport(False, w, h, sharpness, yaw_deg, f"Excessive yaw ({yaw_deg:.1f} deg)")
    return FaceQualityReport(True, w, h, sharpness, yaw_deg, "OK")


class FaceVerificationEngine:
    """ArcFace (InsightFace SCRFD/RetinaFace + ArcFace ONNX) with CPU-safe fallback."""

    def __init__(self) -> None:
        self._app: Any = None
        self.engine_name = "DeterministicFacePatch (CPU-Fallback)"
        try:
            from insightface.app import FaceAnalysis  # type: ignore

            model_root = settings.models_dir / "insightface"
            if model_root.exists():
                app = FaceAnalysis(name="buffalo_l", root=str(model_root), providers=["CPUExecutionProvider"])
                app.prepare(ctx_id=-1, det_size=(320, 320))
                self._app = app
                self.engine_name = "InsightFace-ArcFace (ONNX)"
        except Exception:
            self._app = None

    def extract_embedding(self, image_bgr: np.ndarray) -> tuple[np.ndarray | None, FaceQualityReport]:
        if image_bgr is None or image_bgr.size == 0:
            return None, FaceQualityReport(False, 0, 0, 0.0, 0.0, "Empty image")

        if self._app is not None:
            faces = self._app.get(image_bgr)
            if not faces:
                return None, FaceQualityReport(False, 0, 0, 0.0, 0.0, "No face detected")
            face = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
            x1, y1, x2, y2 = [max(0, int(v)) for v in face.bbox]
            crop = image_bgr[y1:y2, x1:x2]
            yaw = float(face.pose[1]) if getattr(face, "pose", None) is not None else 0.0
            qr = assess_face_quality(crop, yaw_deg=yaw)
            if not qr.passed:
                return None, qr
            return np.asarray(face.normed_embedding, dtype=np.float32), qr

        # Deterministic CPU fallback: extract upper-third head region & compute normalized RGB+edge descriptor
        h, w = image_bgr.shape[:2]
        head_crop = image_bgr[0 : max(32, int(h * 0.34)), int(w * 0.12) : max(int(w * 0.88), int(w * 0.12) + 32)]
        resized = cv2.resize(head_crop, (48, 48), interpolation=cv2.INTER_AREA)
        qr = assess_face_quality(resized, yaw_deg=0.0)
        hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
        hist_h = cv2.calcHist([hsv], [0], None, [16], [0, 180]).flatten()
        hist_s = cv2.calcHist([hsv], [1], None, [16], [0, 256]).flatten()
        hist_v = cv2.calcHist([hsv], [2], None, [16], [0, 256]).flatten()
        vec = np.concatenate([hist_h, hist_s, hist_v]).astype(np.float32)
        norm = float(np.linalg.norm(vec))
        if norm > 1e-8:
            vec /= norm
        return vec, qr


class BodyAndTextReIDEngine:
    """OpenCLIP ViT-B-32 body & text-to-image retriever with IRRA/TransReID/CLIP-ReID plugin slots."""

    def __init__(self, plugin_mode: str = "open_clip") -> None:
        self.plugin_mode = plugin_mode  # "open_clip" | "irra" | "transreid" | "clip_reid"
        self._model: Any = None
        self._preprocess: Any = None
        self._tokenizer: Any = None
        self.engine_name = "DeterministicHSV-HOG (CPU-Fallback)"

        try:
            import open_clip  # type: ignore

            local_ckpt = settings.models_dir / "open_clip" / "ViT-B-32.pt"
            if local_ckpt.exists():
                model, _, preprocess = open_clip.create_model_and_transforms("ViT-B-32", pretrained=str(local_ckpt))
                model.eval()
                self._model = model
                self._preprocess = preprocess
                self._tokenizer = open_clip.get_tokenizer("ViT-B-32")
                self.engine_name = "OpenCLIP-ViT-B-32 (Offline)"
        except Exception:
            self._model = None

    def extract_body_embedding(self, image_bgr: np.ndarray) -> np.ndarray:
        if self._model is not None:
            import torch  # type: ignore
            from PIL import Image

            rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
            tensor = self._preprocess(Image.fromarray(rgb)).unsqueeze(0)
            with torch.no_grad():
                feat = self._model.encode_image(tensor)
                feat = feat / feat.norm(dim=-1, keepdim=True)
            return feat.squeeze(0).cpu().numpy().astype(np.float32)

        # Deterministic CPU fallback: 3-stripe HSV color histogram (upper, torso, lower)
        resized = cv2.resize(image_bgr, (64, 128), interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
        parts = [hsv[0:40, :], hsv[40:88, :], hsv[88:128, :]]
        feats: list[np.ndarray] = []
        for p in parts:
            h_hist = cv2.calcHist([p], [0], None, [18], [0, 180]).flatten()
            s_hist = cv2.calcHist([p], [1], None, [12], [0, 256]).flatten()
            v_hist = cv2.calcHist([p], [2], None, [12], [0, 256]).flatten()
            feats.extend([h_hist, s_hist, v_hist])
        vec = np.concatenate(feats).astype(np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 1e-8 else vec

    def score_text_to_image(self, image_bgr: np.ndarray, query_en: str) -> float:
        if not query_en.strip():
            return 0.5
        if self._model is not None and self._tokenizer is not None:
            import torch  # type: ignore
            from PIL import Image

            rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
            img_t = self._preprocess(Image.fromarray(rgb)).unsqueeze(0)
            txt_t = self._tokenizer([query_en])
            with torch.no_grad():
                i_f = self._model.encode_image(img_t)
                t_f = self._model.encode_text(txt_t)
                i_f /= i_f.norm(dim=-1, keepdim=True)
                t_f /= t_f.norm(dim=-1, keepdim=True)
                sim = float((i_f @ t_f.T).item())
            return max(0.0, min(1.0, (sim + 1.0) / 2.0))

        # Deterministic CPU fallback: check clothing/accessory color keywords in query against HSV pixels
        q = query_en.lower()
        hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
        total_px = max(1, hsv.shape[0] * hsv.shape[1])
        hits: list[float] = []
        if "navy" in q or "blue" in q:
            mask = cv2.inRange(hsv, np.array([95, 70, 35]), np.array([135, 255, 190]))
            hits.append(min(1.0, float(np.count_nonzero(mask)) / (total_px * 0.14)))
        if "amber" in q or "yellow" in q or "orange" in q:
            mask = cv2.inRange(hsv, np.array([12, 90, 90]), np.array([35, 255, 255]))
            hits.append(min(1.0, float(np.count_nonzero(mask)) / (total_px * 0.03)))
        if not hits:
            return 0.65
        return round(float(np.mean(hits)), 4)


def run_stage4_reid(
    suspect_photo_path: Path | str,
    query_text_raw: str,
    person_tracklets: list[dict[str, Any]],
) -> dict[str, Any]:
    """Score all person tracklets against suspect photo + Tamil/English query."""
    translator = OfflineQueryTranslator()
    tr = translator.normalize_to_english(query_text_raw)

    face_engine = FaceVerificationEngine()
    body_engine = BodyAndTextReIDEngine()

    ref_img = cv2.imread(str(suspect_photo_path))
    if ref_img is None:
        raise FileNotFoundError(f"Suspect reference image unreadable: {suspect_photo_path}")

    ref_face_emb, _ = face_engine.extract_embedding(ref_img)
    ref_body_emb = body_engine.extract_body_embedding(ref_img)

    scored: list[ReIDScoreResult] = []
    for trk in person_tracklets:
        if trk.get("object_class") != "person" or not trk.get("keyframes"):
            continue

        best_fused = -1.0
        best_result: ReIDScoreResult | None = None

        for kf in trk["keyframes"]:
            crop = cv2.imread(kf["crop_image_path"])
            if crop is None or crop.size == 0:
                continue

            cand_face_emb, face_qr = face_engine.extract_embedding(crop)
            face_score = (
                _cosine_similarity(ref_face_emb, cand_face_emb)
                if (ref_face_emb is not None and cand_face_emb is not None and face_qr.passed)
                else 0.0
            )
            cand_body_emb = body_engine.extract_body_embedding(crop)
            body_score = _cosine_similarity(ref_body_emb, cand_body_emb)
            text_score = body_engine.score_text_to_image(crop, tr.translated_text)

            # Weighted score fusion (face-dominant when quality gate passes, else body+text)
            if face_qr.passed and face_score > 0.0:
                fused = 0.50 * face_score + 0.35 * body_score + 0.15 * text_score
            else:
                fused = 0.70 * body_score + 0.30 * text_score

            fused = round(max(0.0, min(1.0, fused)), 4)
            if fused > best_fused:
                best_fused = fused
                best_result = ReIDScoreResult(
                    tracklet_id=trk["tracklet_id"],
                    face_score=round(face_score, 4),
                    face_quality_passed=face_qr.passed,
                    body_score=round(body_score, 4),
                    text_score=round(text_score, 4),
                    fused_confidence=fused,
                    best_keyframe=kf,
                    engine_summary=f"{face_engine.engine_name} + {body_engine.engine_name}",
                )

        if best_result is not None:
            scored.append(best_result)

    scored.sort(key=lambda r: r.fused_confidence, reverse=True)
    return {
        "translation": {
            "source_text": tr.source_text,
            "source_lang": tr.source_lang,
            "translated_text": tr.translated_text,
            "engine": tr.engine,
        },
        "engines": {
            "face": face_engine.engine_name,
            "body_text": body_engine.engine_name,
        },
        "results": scored,
    }
