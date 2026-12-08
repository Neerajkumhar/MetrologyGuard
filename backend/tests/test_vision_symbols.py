import cv2
import numpy as np

from app.vision.symbols import detect_dietary_symbol


def _encode_png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return bytes(buf)


def test_detects_green_veg_dot_inside_square():
    img = np.full((300, 300, 3), 255, dtype=np.uint8)
    # Green square border (BGR: dark vibrant green)
    cv2.rectangle(img, (40, 40), (140, 140), (34, 150, 34), thickness=6)
    # Solid green center circle
    cv2.circle(img, (90, 90), 26, (34, 150, 34), thickness=-1)

    res = detect_dietary_symbol(_encode_png(img))
    assert res.status == "veg"
    assert res.bbox is not None
    assert res.confidence >= 0.70
    assert res.detection_method == "opencv_shape"


def test_detects_brown_non_veg_triangle_inside_square():
    img = np.full((300, 300, 3), 255, dtype=np.uint8)
    # Brown-red square border (BGR: reddish-brown)
    color = (28, 42, 165)
    cv2.rectangle(img, (160, 40), (260, 140), color, thickness=6)
    pts = np.array([[210, 62], [182, 122], [238, 122]], np.int32)
    cv2.fillPoly(img, [pts], color)

    res = detect_dietary_symbol(_encode_png(img))
    assert res.status == "non_veg"
    assert res.bbox is not None
    assert res.confidence >= 0.70
    assert res.detection_method == "opencv_shape"


def test_falls_back_cleanly_when_no_symbol_or_uses_text_corroboration():
    img = np.full((240, 240, 3), 255, dtype=np.uint8)
    res_plain = detect_dietary_symbol(_encode_png(img))
    assert res_plain.status == "not_detected"
    assert res_plain.bbox is None

    res_text = detect_dietary_symbol(_encode_png(img), ocr_text="100% Vegetarian Product • Pure Veg")
    assert res_text.status == "veg"
    assert res_text.detection_method == "text_cue"
