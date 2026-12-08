import cv2
import numpy as np
import pytest


def _encode_png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def test_preprocess_contour_crop_blank_and_corrupt():
    from app.vision.preprocess import draw_annotated_image, preprocess_image

    # 1) Synthetic 800x600 table background with clear 400x300 package rectangle
    canvas = np.full((600, 800, 3), 220, dtype=np.uint8)
    cv2.rectangle(canvas, (150, 100), (550, 400), (30, 30, 30), thickness=-1)
    cv2.rectangle(canvas, (160, 110), (540, 390), (250, 250, 250), thickness=-1)
    cv2.putText(canvas, "MRP Rs. 99", (200, 240), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)

    res = preprocess_image(_encode_png(canvas))
    assert res.width == 800
    assert res.height == 600
    assert 270 <= res.pdp_pixel_height <= 320
    assert res.blur_score > 10.0
    assert res.contrast_score > 10.0

    # 2) Explicit crop_box=(10, 10, 200, 250) overrides contour detection
    cropped = preprocess_image(_encode_png(canvas), crop_box=(10, 10, 200, 250))
    assert cropped.pdp_pixel_height == 250

    # 3) Blank white 400x400 image must not divide by zero
    blank = np.full((400, 400, 3), 255, dtype=np.uint8)
    blank_res = preprocess_image(_encode_png(blank))
    assert blank_res.blur_score == 0.0
    assert blank_res.contrast_score == 0.0

    # 4) Corrupt bytes must raise ValueError
    with pytest.raises(ValueError):
        preprocess_image(b"not-a-valid-image-payload")

    # 5) draw_annotated_image returns valid PNG bytes
    annotated = draw_annotated_image(
        _encode_png(canvas),
        [{"bbox": [190, 200, 180, 50], "label": "R-04 MRP", "severity": "pass"}],
    )
    assert annotated.startswith(b"\x89PNG")
