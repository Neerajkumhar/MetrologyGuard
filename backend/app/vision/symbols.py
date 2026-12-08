from dataclasses import dataclass
import re
from typing import Optional
import cv2
import numpy as np


@dataclass
class DietarySymbolResult:
    """Result of OpenCV + text inspection for FSSAI Reg 5(4) Veg / Non-Veg emblem."""

    status: str  # veg | non_veg | not_detected
    confidence: float
    bbox: Optional[tuple[int, int, int, int]]
    detection_method: str  # opencv_shape | text_cue | none
    message: str


_VEG_TEXT_RE = re.compile(
    r"\b(?:100%\s*veg(?:etarian)?|pure\s*veg(?:etarian)?|vegetarian\s*(?:product|food|symbol|emblem)?|suitable\s*for\s*vegetarians|eggless)\b",
    re.IGNORECASE,
)
_NON_VEG_TEXT_RE = re.compile(
    r"\b(?:non[\s-]*veg(?:etarian)?|contains\s+(?:egg|meat|chicken|fish|seafood|gelatin|gelatine))\b",
    re.IGNORECASE,
)


def _detect_square_with_inner_symbol(
    mask: np.ndarray,
    frame_area: float,
    expect_triangle: bool,
) -> Optional[tuple[tuple[int, int, int, int], float]]:
    """Find a compact square border contour enclosing a concentric inner dot or triangle."""
    if frame_area <= 0:
        return None
    contours, hierarchy = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None or len(contours) == 0:
        return None

    hier = hierarchy[0]
    best_match: Optional[tuple[tuple[int, int, int, int], float]] = None
    best_score = 0.0

    for idx, cnt in enumerate(contours):
        x, y, w, h = cv2.boundingRect(cnt)
        if w < 14 or h < 14:
            continue
        aspect = w / float(h)
        if not (0.72 <= aspect <= 1.38):
            continue
        area = float(w * h)
        rel_area = area / frame_area
        if not (0.0003 <= rel_area <= 0.25):
            continue

        peri = cv2.arcLength(cnt, True)
        if peri <= 0:
            continue
        approx = cv2.approxPolyDP(cnt, 0.04 * peri, True)
        if not (4 <= len(approx) <= 8):
            continue

        # Must have a child contour inside the bounding box (hole or inner concentric symbol)
        child_idx = int(hier[idx][2])
        found_inner = False
        inner_conf = 0.0

        # Scan all contours nested inside the square bounding box for concentric centroid
        cx_outer = x + w / 2.0
        cy_outer = y + h / 2.0
        for j, inner in enumerate(contours):
            if j == idx:
                continue
            ix, iy, iw, ih = cv2.boundingRect(inner)
            if iw < 5 or ih < 5 or iw >= w * 0.85 or ih >= h * 0.85:
                continue
            if ix < x or iy < y or (ix + iw) > (x + w) or (iy + ih) > (y + h):
                continue
            cx_in = ix + iw / 2.0
            cy_in = iy + ih / 2.0
            dist = ((cx_in - cx_outer) ** 2 + (cy_in - cy_outer) ** 2) ** 0.5
            if dist > 0.28 * max(w, h):
                continue

            i_area = cv2.contourArea(inner)
            if i_area < 0.04 * area or i_area > 0.70 * area:
                continue
            i_peri = cv2.arcLength(inner, True)
            if i_peri <= 0:
                continue
            i_approx = cv2.approxPolyDP(inner, 0.05 * i_peri, True)

            if expect_triangle:
                # Non-Veg symbol can be FSSAI 2020 triangle (3-4 verts) or legacy circle
                if 3 <= len(i_approx) <= 4:
                    inner_conf = max(inner_conf, 0.90)
                    found_inner = True
                elif len(i_approx) >= 5:
                    inner_conf = max(inner_conf, 0.78)
                    found_inner = True
            else:
                # Veg green dot is circular -> >= 6 vertices or high circularity
                circularity = (4.0 * np.pi * i_area) / (i_peri * i_peri)
                if circularity >= 0.55 or len(i_approx) >= 6:
                    inner_conf = max(inner_conf, 0.90 if circularity >= 0.68 else 0.78)
                    found_inner = True

        if not found_inner and child_idx >= 0:
            # Fallback using OpenCV hierarchy depth if inner region has clear colored pixels
            inner_patch = mask[y + h // 4 : y + (3 * h) // 4, x + w // 4 : x + (3 * w) // 4]
            if inner_patch.size > 0 and float(np.mean(inner_patch > 0)) >= 0.25:
                found_inner = True
                inner_conf = 0.76

        if found_inner and inner_conf > best_score:
            best_score = inner_conf
            best_match = ((int(x), int(y), int(w), int(h)), round(inner_conf, 2))

    return best_match


def detect_dietary_symbol(image_bytes: bytes, ocr_text: str = "") -> DietarySymbolResult:
    """Detect FSSAI Reg 5(4) Veg (green circle in square) or Non-Veg (brown triangle/dot in square) emblem."""
    if not image_bytes:
        return _text_only_fallback(ocr_text)

    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None or bgr.size == 0:
        return _text_only_fallback(ocr_text)

    h, w = bgr.shape[:2]
    frame_area = float(h * w)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)

    # FSSAI Vegetarian Green HSV range
    green_mask = cv2.inRange(hsv, np.array([34, 45, 35]), np.array([88, 255, 255]))
    veg_hit = _detect_square_with_inner_symbol(green_mask, frame_area, expect_triangle=False)

    # FSSAI Non-Vegetarian Brown / Maroon HSV ranges (wrap around 0/180 in OpenCV HSV)
    red_low = cv2.inRange(hsv, np.array([0, 45, 35]), np.array([22, 255, 255]))
    red_high = cv2.inRange(hsv, np.array([162, 45, 35]), np.array([179, 255, 255]))
    brown_mask = cv2.bitwise_or(red_low, red_high)
    non_veg_hit = _detect_square_with_inner_symbol(brown_mask, frame_area, expect_triangle=True)

    if non_veg_hit and (not veg_hit or non_veg_hit[1] >= veg_hit[1]):
        bbox, conf = non_veg_hit
        return DietarySymbolResult(
            status="non_veg",
            confidence=conf,
            bbox=bbox,
            detection_method="opencv_shape",
            message="FSSAI Non-Vegetarian symbol detected on package image (brown triangle/emblem in square).",
        )

    if veg_hit:
        bbox, conf = veg_hit
        return DietarySymbolResult(
            status="veg",
            confidence=conf,
            bbox=bbox,
            detection_method="opencv_shape",
            message="FSSAI Vegetarian symbol detected on package image (green dot in square).",
        )

    return _text_only_fallback(ocr_text)


def _text_only_fallback(ocr_text: str) -> DietarySymbolResult:
    if ocr_text:
        if _NON_VEG_TEXT_RE.search(ocr_text):
            return DietarySymbolResult(
                status="non_veg",
                confidence=0.72,
                bbox=None,
                detection_method="text_cue",
                message="Non-vegetarian declaration inferred from label/listing text.",
            )
        if _VEG_TEXT_RE.search(ocr_text):
            return DietarySymbolResult(
                status="veg",
                confidence=0.72,
                bbox=None,
                detection_method="text_cue",
                message="Vegetarian declaration inferred from label/listing text.",
            )

    return DietarySymbolResult(
        status="not_detected",
        confidence=0.0,
        bbox=None,
        detection_method="none",
        message="Veg/Non-Veg symbol not detected visually or via text cues.",
    )
