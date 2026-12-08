import re
import shutil
import numpy as np


_SCRIPT_RANGES: list[tuple[str, re.Pattern[str]]] = [
    ("hi", re.compile(r"[\u0900-\u097F]")),           # Devanagari
    ("arabic", re.compile(r"[\u0600-\u06FF\u0750-\u077F]")),  # Arabic
    ("ch", re.compile(r"[\u4E00-\u9FFF]")),           # Han / CJK
    ("cyrillic", re.compile(r"[\u0400-\u04FF]")),     # Cyrillic
    ("jpn", re.compile(r"[\u3040-\u30FF]")),          # Hiragana / Katakana
    ("kor", re.compile(r"[\uAC00-\uD7AF]")),          # Hangul
]

_OSD_MAP = {
    "Latin": "latin",
    "Devanagari": "hi",
    "Arabic": "arabic",
    "Han": "ch",
    "Cyrillic": "cyrillic",
    "Japanese": "jpn",
    "Hangul": "kor",
}


def detect_scripts_from_text(text: str) -> list[str]:
    """Identify script families present in extracted text."""
    found: list[str] = []
    for code, pattern in _SCRIPT_RANGES:
        if pattern.search(text):
            found.append(code)
    if re.search(r"[A-Za-z0-9]", text) or not found:
        if "en" not in found:
            found.insert(0, "en")
    return found


class ScriptDetector:
    """Detects dominant script on a package label using Tesseract OSD or lightweight probing."""

    def __init__(self):
        self._has_tesseract = shutil.which("tesseract") is not None

    def detect_scripts(self, image_bgr: np.ndarray) -> list[str]:
        if self._has_tesseract:
            try:
                import pytesseract

                osd = pytesseract.image_to_osd(image_bgr)
                match = re.search(r"Script:\s*(\w+)", osd)
                if match:
                    mapped = _OSD_MAP.get(match.group(1), "en")
                    return [mapped] if mapped == "en" else [mapped, "en"]
            except Exception:
                pass
        return ["en"]
