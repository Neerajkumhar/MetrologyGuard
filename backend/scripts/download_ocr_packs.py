"""Pre-download multilingual OCR language packs into local cache for offline use."""

from pathlib import Path
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings
from app.ocr.engine import EASYOCR_LANG_MAP


def download_all_packs(cache_dir: Path | None = None) -> dict[str, str]:
    target = Path(cache_dir or get_settings().ocr_cache_dir)
    target.mkdir(parents=True, exist_ok=True)
    status: dict[str, str] = {}

    try:
        from rapidocr_onnxruntime import RapidOCR

        RapidOCR()
        status["rapidocr-ppocrv4"] = "cached"
    except Exception as exc:
        status["rapidocr-ppocrv4"] = f"error: {exc}"

    try:
        import easyocr

        easy_dir = target / "easyocr"
        easy_dir.mkdir(parents=True, exist_ok=True)
        for key, langs in EASYOCR_LANG_MAP.items():
            easyocr.Reader(
                langs,
                gpu=False,
                model_storage_directory=str(easy_dir),
                download_enabled=True,
                verbose=False,
            )
            status[f"easyocr-{key}"] = f"cached ({','.join(langs)})"
    except Exception as exc:
        status["easyocr"] = f"error: {exc}"

    return status


if __name__ == "__main__":
    results = download_all_packs()
    for name, state in results.items():
        print(f"[OCR PACK] {name}: {state}")
