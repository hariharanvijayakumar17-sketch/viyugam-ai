"""Offline Tamil <-> English query translation service (ArgosTranslate + IndicTrans2 slot)."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass


TAMIL_UNICODE_RE = re.compile(r"[\u0B80-\u0BFF]")

# Deterministic offline forensic lexicon fallback when .argosmodel weights are not prefetched
FORENSIC_TA_EN_LEXICON: list[tuple[str, str]] = [
    ("நீல நிற சட்டை", "navy blue jacket"),
    ("மஞ்சள் பை", "amber yellow bag"),
    ("வெள்ளை கார்", "white car"),
    ("வெள்ளை காரில்", "in white car"),
    ("கருப்பு சட்டை", "black shirt"),
    ("சிவப்பு சட்டை", "red shirt"),
    ("அணிந்த நபர்", "suspect wearing"),
    ("நபர்", "person"),
    ("மற்றும்", "and"),
    ("தப்பிச் சென்றார்", "escaped"),
    ("கார்", "car"),
    ("பைக்", "motorcycle"),
    ("இருசக்கர வாகனம்", "two-wheeler"),
    ("வாகனம்", "vehicle"),
    ("பை", "bag"),
    ("தொப்பி", "cap"),
    ("தலைக்கவசம்", "helmet"),
]


@dataclass(frozen=True)
class TranslationResult:
    source_text: str
    source_lang: str
    translated_text: str
    engine: str


class OfflineTranslatorBackend(ABC):
    """Swappable offline translation adapter (ArgosTranslate / IndicTrans2)."""

    @property
    @abstractmethod
    def engine_name(self) -> str:
        ...

    @abstractmethod
    def translate_ta_to_en(self, text: str) -> str:
        ...


class ArgosOfflineTranslator(OfflineTranslatorBackend):
    """Wraps argostranslate (CPU CTranslate2 offline .argosmodel package)."""

    def __init__(self) -> None:
        import argostranslate.translate as argos_t  # type: ignore

        installed = argos_t.get_installed_languages()
        ta_lang = next((l for l in installed if l.code == "ta"), None)
        en_lang = next((l for l in installed if l.code == "en"), None)
        if not ta_lang or not en_lang:
            raise RuntimeError("Offline Tamil->English .argosmodel package is not installed")
        self._translation = ta_lang.get_translation(en_lang)
        if self._translation is None:
            raise RuntimeError("No ta->en Argos translation pair available")

    @property
    def engine_name(self) -> str:
        return "ArgosTranslate-CTranslate2 (Offline)"

    def translate_ta_to_en(self, text: str) -> str:
        return str(self._translation.translate(text))


class IndicTrans2PluginSlot(OfflineTranslatorBackend):
    """Clean plugin slot for local IndicTrans2 checkpoints on GPU/edge-server deployments."""

    def __init__(self, checkpoint_dir: str) -> None:
        raise RuntimeError(f"IndicTrans2 checkpoint not loaded from {checkpoint_dir}")

    @property
    def engine_name(self) -> str:
        return "IndicTrans2 (Local Checkpoint)"

    def translate_ta_to_en(self, text: str) -> str:
        return text


class ForensicLexiconFallbackTranslator(OfflineTranslatorBackend):
    """Zero-dependency offline Tamil->English forensic phrase translator fallback."""

    @property
    def engine_name(self) -> str:
        return "ForensicLexiconFallback (Offline CPU)"

    def translate_ta_to_en(self, text: str) -> str:
        out = text
        for ta_phrase, en_phrase in FORENSIC_TA_EN_LEXICON:
            out = out.replace(ta_phrase, en_phrase)
        # Clean extra whitespace while preserving Indian license plate tokens
        return re.sub(r"\s+", " ", out).strip()


class OfflineQueryTranslator:
    """High-level bilingual query normalizer for VIYUGAM AI."""

    def __init__(self) -> None:
        try:
            self._backend: OfflineTranslatorBackend = ArgosOfflineTranslator()
        except Exception:
            self._backend = ForensicLexiconFallbackTranslator()

    @staticmethod
    def detect_language(text: str) -> str:
        return "ta" if TAMIL_UNICODE_RE.search(text or "") else "en"

    def normalize_to_english(self, query_text: str) -> TranslationResult:
        raw = (query_text or "").strip()
        lang = self.detect_language(raw)
        if lang == "en" or not raw:
            return TranslationResult(
                source_text=raw,
                source_lang="en",
                translated_text=raw,
                engine="passthrough-en",
            )
        translated = self._backend.translate_ta_to_en(raw)
        return TranslationResult(
            source_text=raw,
            source_lang="ta",
            translated_text=translated,
            engine=self._backend.engine_name,
        )
