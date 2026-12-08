import cv2
from fastapi.testclient import TestClient
import numpy as np


def _png_bytes() -> bytes:
    img = np.full((600, 800, 3), 245, dtype=np.uint8)
    cv2.rectangle(img, (40, 40), (760, 560), (20, 20, 20), 6)
    cv2.rectangle(img, (60, 60), (740, 140), (30, 30, 30), -1)
    cv2.putText(img, "ACME MASALA CHIPS", (80, 115), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 3)
    cv2.putText(img, "MRP Rs 50.00 (Incl. of all taxes)", (70, 220), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 3)
    cv2.putText(img, "Net Wt: 150 g | Pkd: 11/2026", (70, 300), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 3)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def test_scan_blocked_url_hybrid_verify_rbac_and_corrupt_upload(temp_db, monkeypatch):
    from app.main import create_app
    from app.ocr.engine import set_ocr_manager
    from app.ocr.types import OCRBox, OCRResult
    from app.scraper.url_inspector import ScrapedListing
    import app.routers.inspections as insp_router

    class MockOCRManager:
        def extract(self, image_bgr, language_override=None):
            return OCRResult(
                boxes=[
                    OCRBox("Mfd by Acme Foods Ltd, Jaipur 302001", (20, 40, 400, 28), 0.94, "en"),
                    OCRBox("Masala Chips", (20, 80, 220, 26), 0.92, "en"),
                    OCRBox("Net Wt: 150 g", (20, 120, 200, 26), 0.95, "en"),
                    OCRBox("MRP Rs. 50.00 (Incl. of all taxes)", (20, 160, 340, 28), 0.93, "en"),
                    OCRBox("Pkd: 11/2026 | Best Before: 10/2027 | Batch No: B1234", (20, 200, 320, 24), 0.91, "en"),
                    OCRBox("Consumer Care: 1800-11-9000", (20, 240, 260, 24), 0.90, "en"),
                    OCRBox("FSSAI Lic. No. 10014022002711 | 100% Vegetarian", (20, 280, 360, 24), 0.92, "en"),
                    OCRBox("Ingredients: Potato (65%), Edible Vegetable Oil (32%), Salt (3%).", (20, 320, 440, 24), 0.92, "en"),
                    OCRBox("Nutrition per 100g: Energy 520 kcal, Protein 6g, Carbohydrates 52g, Total Sugars 1g, Added Sugars 0g, Total Fat 32g, Saturated Fat 12g, Trans Fat 0g, Sodium 600mg.", (20, 360, 480, 24), 0.92, "en"),
                ],
                detected_languages=["en"],
                avg_confidence=0.925,
                full_text="Mfd by Acme Foods Ltd, Jaipur 302001\nNet Wt: 150 g",
            )

    set_ocr_manager(MockOCRManager())
    try:
        app = create_app()
        client = TestClient(app)
        assert client.get("/").status_code == 200
        assert client.get("/api/health").status_code == 200
        preflight = client.options(
            "/api/auth/login",
            headers={
                "Origin": "http://10.235.113.173:3000",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://10.235.113.173:3000"

        # Login as primary inspector and admin
        r_insp = client.post("/api/auth/login", json={"email": "inspector@complilens.local", "password": "inspector123"})
        insp_headers = {"Authorization": f"Bearer {r_insp.json()['access_token']}"}
        r_adm = client.post("/api/auth/login", json={"email": "admin@complilens.local", "password": "admin123"})
        adm_headers = {"Authorization": f"Bearer {r_adm.json()['access_token']}"}

        # Create second inspector to test cross-inspector isolation
        client.post(
            "/api/admin/users",
            json={"name": "Second Inspector", "email": "insp2@complilens.local", "password": "pass123", "role": "inspector", "badge_id": "LMO-99"},
            headers=adm_headers,
        )
        r_insp2 = client.post("/api/auth/login", json={"email": "insp2@complilens.local", "password": "pass123"})
        insp2_headers = {"Authorization": f"Bearer {r_insp2.json()['access_token']}"}

        # 1) Corrupt upload -> 400
        bad = client.post(
            "/api/inspections/scan-images",
            files=[("files", ("bad.png", b"not-an-image", "image/png"))],
            data={"panel_types": "pdp", "product_name": "Bad Pack"},
            headers=insp_headers,
        )
        assert bad.status_code == 400

        # 2) Valid image scan -> 201
        ok_scan = client.post(
            "/api/inspections/scan-images",
            files=[("files", ("front.png", _png_bytes(), "image/png"))],
            data={"panel_types": "pdp", "product_name": "Masala Chips", "brand": "Acme", "category": "Food & Beverage"},
            headers=insp_headers,
        )
        assert ok_scan.status_code == 201
        body = ok_scan.json()
        insp_id = body["id"]
        assert body["status"] == "compliant"
        assert body["compliance_score"] == 100
        assert len(body["images"]) == 1
        assert body["images"][0]["annotated_url"]

        # 3) Blocked URL -> fetch_status == "blocked", does NOT add DB row
        before_count = len(client.get("/api/inspections", headers=insp_headers).json()["items"])
        monkeypatch.setattr(
            insp_router,
            "inspect_product_url",
            lambda url: ScrapedListing(fetch_status="blocked", reason="HTTP 403", url=url),
        )
        blocked_res = client.post(
            "/api/inspections/scan-url",
            json={"url": "https://blocked.example.com/p/1"},
            headers=insp_headers,
        )
        assert blocked_res.status_code == 200
        assert blocked_res.json()["fetch_status"] == "blocked"
        after_count = len(client.get("/api/inspections", headers=insp_headers).json()["items"])
        assert after_count == before_count

        # 4) Fallback scan-hybrid -> 201 hybrid record
        hyb = client.post(
            "/api/inspections/scan-hybrid",
            files=[("files", ("screen.png", _png_bytes(), "image/png"))],
            data={
                "source_url": "https://blocked.example.com/p/1",
                "product_name": "Fallback Chips",
                "pasted_text": "Mfd by Acme Foods, Jaipur 302001\nMRP Rs. 50 Incl. of all taxes\nNet Wt 150 g\nPkd 11/2026\nCustomer Care 1800-11-9000",
            },
            headers=insp_headers,
        )
        assert hyb.status_code == 201
        assert hyb.json()["source_type"] == "hybrid"

        # 5) Second inspector can GET, but gets 403 on verify & evidence
        assert client.get(f"/api/inspections/{insp_id}", headers=insp2_headers).status_code == 200
        assert client.patch(
            f"/api/inspections/{insp_id}/verify",
            json={"inspector_notes": "tamper"},
            headers=insp2_headers,
        ).status_code == 403
        assert client.post(
            f"/api/inspections/{insp_id}/evidence",
            files=[("files", ("ev.png", _png_bytes(), "image/png"))],
            headers=insp2_headers,
        ).status_code == 403

        # 6) Owner verify updates declaration severity and recomputes score/status
        ver = client.patch(
            f"/api/inspections/{insp_id}/verify",
            json={
                "inspector_notes": "Verified in person",
                "overrides": [{"rule_code": "R-04", "status": "fail", "severity": "critical", "verified_value": "Missing on sticker"}],
            },
            headers=insp_headers,
        )
        assert ver.status_code == 200
        assert ver.json()["status"] == "non_compliant"
        assert ver.json()["compliance_score"] == 82

        # 7) Export PDF, DOCX, CSV
        assert client.get(f"/api/inspections/{insp_id}/export?format=pdf", headers=insp_headers).headers["content-type"] == "application/pdf"
        assert "wordprocessingml" in client.get(f"/api/inspections/{insp_id}/export?format=docx", headers=insp_headers).headers["content-type"]
        assert "text/csv" in client.get("/api/inspections/export/csv", headers=insp_headers).headers["content-type"]

        # 8) Dashboard stats
        stats = client.get("/api/dashboard/stats", headers=insp_headers)
        assert stats.status_code == 200
        assert stats.json()["total_inspections"] >= 4

        # 9) Blank image with 0 OCR boxes completes deterministically as non_compliant (no 500)
        class EmptyOCRManager:
            def extract(self, image_bgr, language_override=None):
                return OCRResult(boxes=[], detected_languages=["en"], avg_confidence=0.0, full_text="")

        set_ocr_manager(EmptyOCRManager())
        blank = np.full((300, 300, 3), 255, dtype=np.uint8)
        ok_b, buf_b = cv2.imencode(".png", blank)
        assert ok_b
        blank_res = client.post(
            "/api/inspections/scan-images",
            files=[("files", ("blank.png", buf_b.tobytes(), "image/png"))],
            data={"panel_types": "pdp", "product_name": ""},
            headers=insp_headers,
        )
        assert blank_res.status_code == 201
        assert blank_res.json()["status"] == "non_compliant"

        # 10) Corrupt evidence upload inside scan-images -> 400; 0-byte scan-hybrid -> 400
        bad_ev = client.post(
            "/api/inspections/scan-images",
            files=[
                ("files", ("front.png", _png_bytes(), "image/png")),
                ("files", ("bad_ev.png", b"corrupt", "image/png")),
            ],
            data={"panel_types": "pdp,evidence", "product_name": "Test"},
            headers=insp_headers,
        )
        assert bad_ev.status_code == 400

        empty_hyb = client.post(
            "/api/inspections/scan-hybrid",
            files=[("files", ("empty.png", b"", "image/png"))],
            data={"source_url": "https://blocked.example.com/p/1", "pasted_text": "   "},
            headers=insp_headers,
        )
        assert empty_hyb.status_code == 400

        # 11) Verify on blank scan preserves avg_conf=0.0 (needs_review, not compliant) and rejects invalid severity
        blank_id = blank_res.json()["id"]
        bad_sev = client.patch(
            f"/api/inspections/{blank_id}/verify",
            json={"overrides": [{"rule_code": "R-04", "status": "pass", "severity": "bogus"}]},
            headers=insp_headers,
        )
        assert bad_sev.status_code == 422

        # 12) Admin can update another inspector's inspection; negative dimensions rejected (400)
        neg_dim = client.patch(
            f"/api/inspections/{insp_id}/verify",
            json={"package_width_cm": -5.0},
            headers=adm_headers,
        )
        assert neg_dim.status_code == 422
        assert client.patch(
            f"/api/inspections/{insp_id}/verify",
            json={"inspector_notes": "Admin checked"},
            headers=adm_headers,
        ).status_code == 200

        # 13) Multi-image URL scan analyzes ALL images, skips tiny FSSAI/veg icon & corrupt file, and detects BACK panel
        class MultiImageOCRManager:
            def extract(self, image_bgr, language_override=None):
                h, w = image_bgr.shape[:2]
                if w == 900:
                    return OCRResult(
                        boxes=[
                            OCRBox("Mfd by Rajbaan Foods Pvt Ltd, Jaipur 302001", (20, 40, 450, 28), 0.94, "en"),
                            OCRBox("Net Wt: 250 g", (20, 90, 200, 28), 0.95, "en"),
                            OCRBox("MRP Rs. 199.00 (Incl. of all taxes)", (20, 140, 360, 28), 0.94, "en"),
                            OCRBox("Pkd: 11/2026", (20, 190, 180, 24), 0.92, "en"),
                            OCRBox("Consumer Care: 1800-11-2233", (20, 240, 280, 24), 0.91, "en"),
                        ],
                        detected_languages=["en"],
                        avg_confidence=0.93,
                        full_text="Mfd by Rajbaan Foods Pvt Ltd, Jaipur 302001\nNet Wt: 250 g\nMRP Rs. 199.00 (Incl. of all taxes)\nPkd: 11/2026",
                    )
                return OCRResult(
                    boxes=[OCRBox("RAJBAAN MASALA CHAI", (30, 50, 300, 40), 0.95, "en")],
                    detected_languages=["en"],
                    avg_confidence=0.95,
                    full_text="RAJBAAN MASALA CHAI",
                )

        def _img_w(w: int, h: int) -> bytes:
            im = np.full((h, w, 3), 245, dtype=np.uint8)
            cv2.rectangle(im, (10, 10), (w - 10, h - 10), (20, 20, 20), 4)
            cv2.putText(im, f"IMG {w}x{h}", (20, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
            ok_i, buf_i = cv2.imencode(".png", im)
            assert ok_i
            return buf_i.tobytes()

        set_ocr_manager(MultiImageOCRManager())
        monkeypatch.setattr(
            insp_router,
            "inspect_product_url",
            lambda url: ScrapedListing(
                fetch_status="ok",
                reason=None,
                url=url,
                product_name="Rajbaan Masala Chai 250g",
                brand="Rajbaan",
                listing_fields={},
                downloaded_images=[
                    ("front.png", _img_w(800, 600)),
                    ("veg_dot_badge.png", _img_w(100, 100)),
                    ("corrupt.png", b"not-an-image"),
                    ("front_angle2.png", _img_w(820, 600)),
                    ("back_pack.png", _img_w(900, 600)),
                ],
            ),
        )
        fk_scan = client.post(
            "/api/inspections/scan-url",
            json={"url": "https://www.flipkart.com/rajbaan-masala-chai/p/itm123"},
            headers=insp_headers,
        )
        assert fk_scan.status_code == 200
        fk_body = fk_scan.json()
        assert fk_body["fetch_status"] == "ok"
        panel_types_saved = [img["panel_type"] for img in fk_body["images"]]
        assert set(panel_types_saved) == {"pdp", "back"}
        assert len(panel_types_saved) == 3
        assert panel_types_saved.count("pdp") == 2
        assert panel_types_saved.count("back") == 1
        res_by_code = {r["rule_code"]: r for r in fk_body["results"]}
        assert res_by_code["R-01"]["status"] == "pass"
        assert res_by_code["R-03"]["status"] == "pass"
        assert res_by_code["R-04"]["status"] == "pass"
        assert res_by_code["R-05"]["status"] == "pass"
    finally:
        set_ocr_manager(None)
