from dataclasses import dataclass, field


@dataclass
class OCRBox:
    """Normalized OCR detection box."""

    text: str
    bbox: tuple[int, int, int, int]  # (x, y, w, h)
    confidence: float
    script: str = "en"


@dataclass
class OCRResult:
    """Aggregated OCR output for a single image."""

    boxes: list[OCRBox] = field(default_factory=list)
    detected_languages: list[str] = field(default_factory=list)
    avg_confidence: float = 0.0
    full_text: str = ""
