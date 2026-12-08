from dataclasses import dataclass
import cv2
import numpy as np


@dataclass
class PreprocessResult:
    """Output of OpenCV image preprocessing and quality analysis."""

    enhanced_bgr: np.ndarray
    original_bgr: np.ndarray
    width: int
    height: int
    pdp_pixel_height: int
    blur_score: float
    contrast_score: float


def _resize_to_max_edge(img: np.ndarray, max_edge: int = 2000) -> np.ndarray:
    h, w = img.shape[:2]
    longest = max(h, w)
    if longest <= max_edge:
        return img
    scale = max_edge / float(longest)
    return cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)


def _detect_pdp_height(gray: np.ndarray) -> int:
    """Detect the largest package quadrilateral contour and return its bounding height."""
    h, w = gray.shape[:2]
    frame_area = float(h * w)
    if frame_area <= 0:
        return h

    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 40, 140)
    edges = cv2.dilate(edges, np.ones((3, 3), dtype=np.uint8), iterations=1)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    best_height = h
    best_area = 0.0
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < 0.20 * frame_area or area > 0.98 * frame_area:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.03 * peri, True)
        if 4 <= len(approx) <= 8 and area > best_area:
            _, _, _, bh = cv2.boundingRect(approx)
            if bh > 0:
                best_area = area
                best_height = bh
    return int(best_height)


def _enhance_clahe(bgr: np.ndarray) -> np.ndarray:
    """Normalize lighting and local contrast using CLAHE on LAB L-channel."""
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_norm = clahe.apply(l_ch)
    merged = cv2.merge((l_norm, a_ch, b_ch))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def preprocess_image(
    image_bytes: bytes,
    crop_box: tuple[int, int, int, int] | None = None,
) -> PreprocessResult:
    """Decode, resize, enhance, and score image sharpness, contrast, and PDP height."""
    if not image_bytes:
        raise ValueError("Empty image payload")

    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if decoded is None or decoded.size == 0:
        raise ValueError("Invalid or corrupt image")

    raw_h, raw_w = decoded.shape[:2]
    original = _resize_to_max_edge(decoded, max_edge=2000)
    height, width = original.shape[:2]
    scale_y = height / float(max(1, raw_h))
    gray = cv2.cvtColor(original, cv2.COLOR_BGR2GRAY)

    if crop_box is not None:
        _, _, _, ch = crop_box
        scaled_ch = int(round(ch * scale_y))
        pdp_height = max(1, min(height, scaled_ch))
    else:
        pdp_height = _detect_pdp_height(gray)

    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    contrast_score = float(np.std(gray))
    enhanced = _enhance_clahe(original)

    return PreprocessResult(
        enhanced_bgr=enhanced,
        original_bgr=original,
        width=width,
        height=height,
        pdp_pixel_height=pdp_height,
        blur_score=round(blur_score, 2),
        contrast_score=round(contrast_score, 2),
    )


def draw_annotated_image(image_bytes: bytes, boxes: list[dict]) -> bytes:
    """Render color-coded declaration bounding boxes onto an image and return PNG bytes."""
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Invalid or corrupt image")

    img = _resize_to_max_edge(img, max_edge=2000).copy()
    palette = {
        "pass": (94, 197, 34),       # Green in BGR
        "warning": (11, 158, 245),   # Amber
        "critical": (68, 68, 239),   # Red
        "fail": (68, 68, 239),
    }

    for item in boxes:
        bbox = item.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        x, y, w, h = [int(v) for v in bbox]
        sev = str(item.get("severity", "pass")).lower()
        color = palette.get(sev, (200, 120, 40))
        cv2.rectangle(img, (x, y), (x + w, y + h), color, 3)
        label = str(item.get("label", ""))[:40]
        if label:
            cv2.rectangle(img, (x, max(0, y - 22)), (x + max(100, len(label) * 9), y), color, -1)
            cv2.putText(img, label, (x + 4, max(14, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

    ok, out = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("Failed to encode annotated image")
    return out.tobytes()
