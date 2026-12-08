from collections import OrderedDict
from pathlib import Path
from threading import Lock
from typing import Callable, Protocol
import shutil
import numpy as np

from app.config import get_settings
from app.ocr.script_detector import ScriptDetector, detect_scripts_from_text
from app.ocr.types import OCRBox, OCRResult

# Mapping of normalized CompliLens language/script keys to EasyOCR language lists
EASYOCR_LANG_MAP: dict[str, list[str]] = {
    "en": ["en"],
    "latin": ["en", "fr", "de", "es", "pt"],
    "hi": ["hi", "en"],
    "arabic": ["ar", "en"],
    "ch": ["ch_sim", "en"],
    "cyrillic": ["ru", "en"],
    "jpn": ["ja", "en"],
    "kor": ["ko", "en"],
}


class OCRProvider(Protocol):
    def run(self, image_bgr: np.ndarray) -> list[OCRBox]:
        ...


def _poly_to_xywh(poly: list[list[float]]) -> tuple[int, int, int, int]:
    xs = [float(p[0]) for p in poly]
    ys = [float(p[1]) for p in poly]
    x0, y0 = int(min(xs)), int(min(ys))
    x1, y1 = int(max(xs)), int(max(ys))
    return (x0, y0, max(1, x1 - x0), max(1, y1 - y0))


class RapidOCRProvider:
    """Fast PP-OCRv4 ONNX provider for English/Latin/CJK labels."""

    def __init__(self, lang: str = "en"):
        from rapidocr_onnxruntime import RapidOCR

        self.lang = lang
        self._engine = RapidOCR()

    def run(self, image_bgr: np.ndarray) -> list[OCRBox]:
        result, _ = self._engine(image_bgr)
        if not result:
            return []
        boxes: list[OCRBox] = []
        for poly, text, conf in result:
            if not text or not str(text).strip():
                continue
            boxes.append(
                OCRBox(
                    text=str(text).strip(),
                    bbox=_poly_to_xywh(poly),
                    confidence=round(float(conf), 4),
                    script=self.lang,
                )
            )
        return boxes


class EasyOCRProvider:
    """Offline multilingual provider supporting 80+ scripts from local cache."""

    def __init__(self, lang: str, cache_dir: Path):
        import easyocr

        self.lang = lang
        lang_list = EASYOCR_LANG_MAP.get(lang, ["en"])
        model_dir = cache_dir / "easyocr"
        model_dir.mkdir(parents=True, exist_ok=True)
        self._reader = easyocr.Reader(
            lang_list,
            gpu=False,
            model_storage_directory=str(model_dir),
            download_enabled=False,
            verbose=False,
        )

    def run(self, image_bgr: np.ndarray) -> list[OCRBox]:
        results = self._reader.readtext(image_bgr)
        boxes: list[OCRBox] = []
        for poly, text, conf in results:
            if not text or not str(text).strip():
                continue
            boxes.append(
                OCRBox(
                    text=str(text).strip(),
                    bbox=_poly_to_xywh(poly),
                    confidence=round(float(conf), 4),
                    script=self.lang,
                )
            )
        return boxes


class TesseractOCRProvider:
    """Fallback Tesseract OCR provider when binary is installed on PATH."""

    _TESS_LANG_MAP = {
        "en": "eng",
        "latin": "eng+fra+deu+spa+por",
        "hi": "hin+eng",
        "arabic": "ara+eng",
        "ch": "chi_sim+eng",
        "cyrillic": "rus+eng",
        "jpn": "jpn+eng",
        "kor": "kor+eng",
    }

    def __init__(self, lang: str, cache_dir: Path):
        self.lang = lang
        self.tess_lang = self._TESS_LANG_MAP.get(lang, "eng")
        self.tessdata_dir = cache_dir / "tessdata"

    def run(self, image_bgr: np.ndarray) -> list[OCRBox]:
        import pytesseract

        config = f'--tessdata-dir "{self.tessdata_dir}"' if self.tessdata_dir.exists() else ""
        data = pytesseract.image_to_data(
            image_bgr,
            lang=self.tess_lang,
            config=config,
            output_type=pytesseract.Output.DICT,
        )
        boxes: list[OCRBox] = []
        n = len(data.get("text", []))
        for i in range(n):
            txt = (data["text"][i] or "").strip()
            conf = float(data["conf"][i])
            if not txt or conf < 0:
                continue
            boxes.append(
                OCRBox(
                    text=txt,
                    bbox=(int(data["left"][i]), int(data["top"][i]), int(data["width"][i]), int(data["height"][i])),
                    confidence=round(conf / 100.0, 4),
                    script=self.lang,
                )
            )
        return boxes


def default_provider_factory(lang: str, cache_dir: Path) -> OCRProvider:
    """Select RapidOCR for primary en/ch, EasyOCR for multilingual scripts, or Tesseract."""
    if lang == "en":
        return RapidOCRProvider(lang="en")
    try:
        return EasyOCRProvider(lang=lang, cache_dir=cache_dir)
    except Exception:
        if shutil.which("tesseract"):
            return TesseractOCRProvider(lang=lang, cache_dir=cache_dir)
        return RapidOCRProvider(lang=lang)


class OCRManager:
    """Thread-safe multilingual OCR manager with bounded LRU model cache."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        max_cached_models: int = 2,
        provider_factory: Callable[[str, Path], OCRProvider] | None = None,
        script_detector: ScriptDetector | None = None,
    ):
        self.cache_dir = Path(cache_dir or get_settings().ocr_cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_cached_models = max(1, max_cached_models)
        self._provider_factory = provider_factory or default_provider_factory
        self._detector = script_detector or ScriptDetector()
        self._cache: OrderedDict[str, OCRProvider] = OrderedDict()
        self._lock = Lock()

    def _get_provider(self, lang: str) -> OCRProvider:
        with self._lock:
            if lang in self._cache:
                self._cache.move_to_end(lang)
                return self._cache[lang]
            provider = self._provider_factory(lang, self.cache_dir)
            self._cache[lang] = provider
            while len(self._cache) > self.max_cached_models:
                self._cache.popitem(last=False)
            return provider

    def extract(self, image_bgr: np.ndarray, language_override: str | None = None) -> OCRResult:
        """Auto-detect script (unless overridden) and extract normalized OCR boxes."""
        auto_mode = not language_override or language_override.lower() == "auto"
        if not auto_mode:
            target_langs = [language_override.lower()]  # type: ignore[union-attr]
        else:
            target_langs = self._detector.detect_scripts(image_bgr)

        primary = target_langs[0] if target_langs else "en"
        boxes = list(self._get_provider(primary).run(image_bgr))

        # On auto-detect, if primary script yields empty/low-confidence on a non-blank image, probe multilingual packs
        if auto_mode and image_bgr.size > 0 and float(np.std(image_bgr)) > 5.0:
            primary_conf = (sum(b.confidence for b in boxes) / len(boxes)) if boxes else 0.0
            if not boxes or primary_conf < 0.65:
                for probe_lang in ("hi", "arabic", "ch", "latin"):
                    if probe_lang == primary:
                        continue
                    try:
                        probe_boxes = self._get_provider(probe_lang).run(image_bgr)
                    except Exception:
                        continue
                    probe_conf = (sum(b.confidence for b in probe_boxes) / len(probe_boxes)) if probe_boxes else 0.0
                    if probe_boxes and (not boxes or probe_conf > primary_conf):
                        boxes = probe_boxes
                        primary = probe_lang
                        primary_conf = probe_conf
                        if probe_conf >= 0.65:
                            break

        if boxes and auto_mode:
            joined = " ".join(b.text for b in boxes)
            detected = detect_scripts_from_text(joined)
            if primary not in detected:
                detected.insert(0, primary)
        else:
            detected = target_langs or [primary]

        if not boxes:
            return OCRResult(boxes=[], detected_languages=detected, avg_confidence=0.0, full_text="")

        avg_conf = round(sum(b.confidence for b in boxes) / len(boxes), 4)
        full_text = "\n".join(b.text for b in boxes)
        return OCRResult(
            boxes=boxes,
            detected_languages=detected,
            avg_confidence=avg_conf,
            full_text=full_text,
        )


_ocr_manager_override: OCRManager | None = None


def set_ocr_manager(manager: OCRManager | None) -> None:
    global _ocr_manager_override
    _ocr_manager_override = manager


def get_ocr_manager() -> OCRManager:
    global _ocr_manager_override
    if _ocr_manager_override is None:
        _ocr_manager_override = OCRManager()
    return _ocr_manager_override
