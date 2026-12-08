import numpy as np


def test_ocr_manager_lru_eviction_and_multilingual_routing(tmp_path):
    from app.ocr.engine import OCRManager
    from app.ocr.types import OCRBox

    loaded_langs: list[str] = []

    class FakeDetector:
        def __init__(self, script_to_return: str):
            self.script_to_return = script_to_return

        def detect_scripts(self, image_bgr: np.ndarray) -> list[str]:
            return [self.script_to_return]

    class FakeProvider:
        def __init__(self, lang: str):
            self.lang = lang

        def run(self, image_bgr: np.ndarray) -> list[OCRBox]:
            if self.lang == "empty":
                return []
            samples = {
                "hi": "निर्माता नमस्ते",
                "arabic": "أقصى سعر التجزئة",
                "en": "MRP Rs 100",
            }
            return [
                OCRBox(
                    text=samples.get(self.lang, f"sample-{self.lang}"),
                    bbox=(10, 20, 100, 30),
                    confidence=0.92,
                    script=self.lang,
                )
            ]

    def factory(lang: str, cache_dir):
        loaded_langs.append(lang)
        return FakeProvider(lang)

    detector = FakeDetector("hi")
    mgr = OCRManager(
        cache_dir=tmp_path,
        max_cached_models=2,
        provider_factory=factory,
        script_detector=detector,
    )

    dummy_img = np.zeros((100, 100, 3), dtype=np.uint8)

    # 1) Auto-detect routes to 'hi'
    res_hi = mgr.extract(dummy_img)
    assert res_hi.detected_languages == ["hi"]
    assert res_hi.full_text == "निर्माता नमस्ते"
    assert res_hi.avg_confidence == 0.92

    # 2) Language override bypasses auto-detect
    res_ar = mgr.extract(dummy_img, language_override="arabic")
    assert res_ar.detected_languages == ["arabic"]
    assert list(mgr._cache.keys()) == ["hi", "arabic"]

    # 3) Loading 3rd language 'en' evicts least-recently-used ('hi'), capping at 2
    detector.script_to_return = "en"
    res_en = mgr.extract(dummy_img)
    assert res_en.detected_languages == ["en"]
    assert list(mgr._cache.keys()) == ["arabic", "en"]
    assert len(mgr._cache) == 2

    # 4) Empty OCR result yields avg_confidence == 0.0 and full_text == ""
    res_empty = mgr.extract(dummy_img, language_override="empty")
    assert res_empty.boxes == []
    assert res_empty.avg_confidence == 0.0
    assert res_empty.full_text == ""
