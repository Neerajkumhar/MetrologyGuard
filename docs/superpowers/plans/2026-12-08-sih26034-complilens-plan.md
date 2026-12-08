# CompliLens (SIH26034) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a ₹0, full-standard SIH26034 Legal Metrology (Packaged Commodities) Rules, 2011 compliance platform supporting multi-panel package scanning, multilingual auto-detect offline OCR, e-commerce URL inspection with blocked-site fallback, font-size/readability checks, shared repository/dashboard with RBAC, and PDF/DOCX/CSV exports.

**Architecture:** Decoupled responsive Next.js (App Router + Tailwind CSS) frontend communicating over REST/JWT with a Python 3.12 FastAPI backend. The backend orchestrates OpenCV image quality/contour analysis, LRU-cached multilingual OCR (pre-downloaded PaddleOCR + Tesseract/EasyOCR packs with script auto-detection), respectful `httpx` e-commerce metadata/image extraction, a deterministic 2011 Rules validation engine, SQLModel persistence (SQLite dev / PostgreSQL prod), and ReportLab/python-docx/CSV exporters behind a pluggable `StorageBackend`.

**Tech Stack:** Python 3.12, FastAPI, SQLModel, OpenCV (`opencv-python-headless`), PaddleOCR, EasyOCR / Tesseract (`pytesseract`), `httpx`, `beautifulsoup4`, `extruct`, `reportlab`, `python-docx`, `pytest`; Next.js (App Router, TypeScript), Tailwind CSS, Recharts.

**Spec:** `C:\Users\Lenovo\.gemini\antigravity-cli\brain\517288dc-f891-4c8f-add4-01df6609b30f\2026-12-08-sih26034-complilens-design.md`

## Global Constraints

- Target repository path: `C:\Users\Lenovo\Downloads\complilens`.
- Strictly ₹0 cost: 100% open-source packages, SQLite local dev / free-tier PostgreSQL prod, local disk or free Supabase storage, Vercel + Hugging Face Spaces (16 GB RAM Docker) deployment.
- Offline-ready multilingual OCR: `backend/scripts/download_ocr_packs.py` downloads and caches language packs upfront into `backend/ocr_cache/` (`en`, `latin`, `hi`, `arabic`, `ch` + multi-script fallback packs); max 2 heavy OCR models resident in RAM via LRU cache.
- Never bypass CAPTCHAs, HTTP 403/429 blocks, or anti-bot walls on e-commerce sites; return `{ fetch_status: "blocked" }` without persisting an incomplete DB row.
- Deterministic status mapping: any `Critical` rule failure forces `non_compliant`; `0` Critical + (`>= 1` Warning or `avg_ocr_confidence < min_ocr_confidence`) forces `needs_review`; otherwise `compliant`.
- RBAC: `Inspector` can view/search/export all repository records and edit/verify/attach evidence only to own inspections; `Admin` has full access plus user, rule-weight, and threshold management.
- Never silently pass blurry/empty scans or fabricate undetected declarations.

## Review Focus

1. **OCR symbol & mixed-script noise (`₹` vs `Rs.`/`INR`, `O` vs `0`, mixed Hindi+English text, expiry-only labels):** Rule matcher must normalize currency/unit OCR artifacts, match multilingual keywords across mixed scripts, and never treat `Best Before` / `Exp` as `Mfg/Pkd` (`R-05`) — *tested in Task 5 (`tests/test_rules_engine.py`)*.
2. **Blocked e-commerce URL or timeout (`403`/`429`/CAPTCHA HTML/`TimeoutException`):** `scan-url` must return `fetch_status="blocked"` without saving any DB record and without attempting bypass, while `scan-hybrid` must persist fallback screenshots + pasted text cleanly — *tested in Task 6 & Task 8 (`tests/test_url_scraper.py`, `tests/test_inspections_api.py`)*.
3. **Low-res e-commerce thumbnails (`< 500px`) & uncalibrated photos in `R-07`:** `R-07` must mark `< 500px` URL thumbnails `N/A - web thumbnail` (`pass`) and must never raise `Critical` when `width_cm`/`height_cm` are omitted — *tested in Task 3 & Task 5 (`tests/test_vision_pipeline.py`, `tests/test_rules_engine.py`)*.
4. **Cross-inspector authorization leak:** `PATCH /api/inspections/{id}/verify` and `POST /api/inspections/{id}/evidence` must return `403` for a non-owner `Inspector` while allowing `GET` read access and `Admin` writes — *tested in Task 8 (`tests/test_inspections_api.py`)*.
5. **Corrupt upload bytes or blank 0-text image:** Upload endpoints must reject invalid image bytes with `400`, and blank images with 0 OCR boxes must complete deterministically as `non_compliant` without divide-by-zero errors — *tested in Task 3 & Task 8 (`tests/test_vision_pipeline.py`, `tests/test_inspections_api.py`)*.

---

## File Structure Map

```text
C:\Users\Lenovo\Downloads\complilens\
├── README.md
├── docker-compose.yml
├── docs\
│   ├── architecture-and-deployment.md
│   └── superpowers\
│       ├── specs\2026-12-08-sih26034-complilens-design.md
│       └── plans\2026-12-08-sih26034-complilens-plan.md
├── backend\
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── scripts\download_ocr_packs.py
│   ├── app\
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── db.py
│   │   ├── models.py
│   │   ├── storage.py
│   │   ├── seed.py
│   │   ├── auth.py
│   │   ├── vision\preprocess.py
│   │   ├── ocr\
│   │   │   ├── types.py
│   │   │   ├── script_detector.py
│   │   │   └── engine.py
│   │   ├── rules\
│   │   │   ├── keywords.py
│   │   │   ├── scoring.py
│   │   │   └── evaluator.py
│   │   ├── scraper\url_inspector.py
│   │   ├── exports\
│   │   │   ├── pdf_report.py
│   │   │   ├── docx_report.py
│   │   │   └── csv_export.py
│   │   └── routers\
│   │       ├── auth.py
│   │       ├── admin.py
│   │       ├── inspections.py
│   │       └── dashboard.py
│   └── tests\
│       ├── conftest.py
│       ├── test_db_seed.py
│       ├── test_auth_admin.py
│       ├── test_vision_pipeline.py
│       ├── test_ocr_engine.py
│       ├── test_rules_engine.py
│       ├── test_url_scraper.py
│       ├── test_exports.py
│       └── test_inspections_api.py
└── frontend\
    ├── package.json
    ├── next.config.ts
    └── src\
        ├── lib\api.ts
        ├── lib\auth.tsx
        ├── components\
        │   ├── Navbar.tsx
        │   ├── BBoxCanvas.tsx
        │   └── StatusBadge.tsx
        └── app\
            ├── layout.tsx
            ├── login\page.tsx
            ├── page.tsx
            ├── scan\page.tsx
            ├── inspections\[id]\page.tsx
            ├── repository\page.tsx
            └── admin\page.tsx
```

---

### Task 1: Project Scaffolding, Specs Copy, Config, DB Models, Storage & Seed

**Files:**
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\requirements.txt`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\config.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\db.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\models.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\storage.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\seed.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\tests\conftest.py`
- Test: `C:\Users\Lenovo\Downloads\complilens\backend\tests\test_db_seed.py`

**Interfaces:**
- Produces:
  - `Settings` in `app.config` (`get_settings() -> Settings`)
  - `get_session() -> Generator[Session, None, None]`, `init_db(engine=None) -> None` in `app.db`
  - SQLModel tables in `app.models`: `User`, `Inspection`, `InspectionImage`, `DeclarationResult`, `RuleConfig`, `SystemSettings`
  - `StorageBackend` protocol, `LocalStorageBackend`, `SupabaseStorageBackend`, `get_storage() -> StorageBackend` in `app.storage` (`save_bytes(rel_path: str, data: bytes) -> str`, `read_bytes(stored_path: str) -> bytes`, `public_url(stored_path: str) -> str`)
  - `seed_initial_data(session: Session) -> None` in `app.seed`

- [ ] **Step 1: Initialize project folder, copy design doc & plan, create `requirements.txt` and `pytest` config**
  - Create `C:\Users\Lenovo\Downloads\complilens` and `git init`.
  - Copy the approved design doc and this plan into `docs\superpowers\specs\` and `docs\superpowers\plans\`.
  - Write `backend\requirements.txt` pinning `fastapi`, `uvicorn[standard]`, `sqlmodel`, `pyjwt`, `passlib[bcrypt]`, `bcrypt==4.0.1`, `python-multipart`, `opencv-python-headless`, `numpy`, `pillow`, `paddlepaddle`, `paddleocr`, `easyocr`, `pytesseract`, `httpx`, `beautifulsoup4`, `extruct`, `reportlab`, `python-docx`, `pytest`.

- [ ] **Step 2: Write the failing test `backend\tests\test_db_seed.py`**
```python
def test_init_and_seed_idempotent(session, tmp_path):
    from app.models import User, RuleConfig, SystemSettings, Inspection
    from app.seed import seed_initial_data
    from app.storage import LocalStorageBackend

    seed_initial_data(session)
    seed_initial_data(session)  # must remain idempotent

    users = session.exec(select(User)).all()
    rules = session.exec(select(RuleConfig)).all()
    settings = session.exec(select(SystemSettings)).all()
    inspections = session.exec(select(Inspection)).all()

    assert {u.role for u in users} == {"admin", "inspector"}
    assert len(rules) == 8  # R-01 .. R-08
    assert len(settings) == 1
    assert settings[0].min_blur_variance == 80.0
    assert settings[0].min_font_ratio_pct == 1.5
    assert settings[0].min_ocr_confidence == 0.65
    assert len(inspections) >= 2

    storage = LocalStorageBackend(tmp_path)
    key = storage.save_bytes("test/sample.txt", b"hello")
    assert storage.read_bytes(key) == b"hello"
```

- [ ] **Step 3: Run test to verify it fails**
  - Run: `pytest backend/tests/test_db_seed.py -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'app'`)

- [ ] **Step 4: Implement `config.py`, `models.py`, `db.py`, `storage.py`, `seed.py`, and `tests/conftest.py`**
  - `config.py`: `DATABASE_URL` defaulting to `sqlite:///./complilens.db`, `UPLOAD_DIR`, `OCR_CACHE_DIR`, `JWT_SECRET`, `STORAGE_BACKEND` (`local` | `supabase`).
  - `models.py`: All 6 SQLModel tables with exact columns from Spec §5.3 (`User`, `Inspection`, `InspectionImage`, `DeclarationResult`, `RuleConfig`, `SystemSettings`).
  - `storage.py`: `LocalStorageBackend` (path-traversal safe `resolve()` check inside root) + `SupabaseStorageBackend` (using `httpx` REST Storage API when configured).
  - `seed.py`: Seeds `admin@complilens.local` (`admin123`), `inspector@complilens.local` (`inspector123`), `R-01`..`R-08` defaults (`weight_critical=18`, `weight_warning=7`), default `SystemSettings`, and 3 realistic sample inspections owned by the demo Inspector.

- [ ] **Step 5: Run test to verify it passes and commit**
  - Run: `pytest backend/tests/test_db_seed.py -v`
  - Expected: PASS
  - Commit: `feat: scaffold project, config, database schema, storage backend, and seed data`

---

### Task 2: Authentication, JWT RBAC & Admin Endpoints

**Files:**
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\auth.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\routers\auth.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\routers\admin.py`
- Test: `C:\Users\Lenovo\Downloads\complilens\backend\tests\test_auth_admin.py`

**Interfaces:**
- Consumes: `User`, `RuleConfig`, `SystemSettings` (`app.models`), `get_session` (`app.db`), `get_settings` (`app.config`)
- Produces:
  - `hash_password(password: str) -> str`, `verify_password(plain: str, hashed: str) -> bool`
  - `create_access_token(user: User) -> str`
  - `get_current_user(...) -> User`, `require_admin(...) -> User`, `ensure_owner_or_admin(user: User, owner_id: int) -> None`
  - FastAPI routers `auth.router` (`/api/auth/login`, `/api/auth/me`) and `admin.router` (`/api/admin/users`, `/api/admin/rules`, `/api/admin/settings`)

- [ ] **Step 1: Write the failing test `backend\tests\test_auth_admin.py`**
```python
def test_login_and_rbac_admin_routes(client):
    # Inspector logs in
    r = client.post("/api/auth/login", json={"email": "inspector@complilens.local", "password": "inspector123"})
    assert r.status_code == 200
    insp_token = r.json()["access_token"]

    # /me returns inspector role
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {insp_token}"})
    assert me.status_code == 200 and me.json()["role"] == "inspector"

    # Inspector blocked from admin routes
    r_forbidden = client.get("/api/admin/users", headers={"Authorization": f"Bearer {insp_token}"})
    assert r_forbidden.status_code == 403

    # Admin logs in and updates rule weight + global threshold
    r_adm = client.post("/api/auth/login", json={"email": "admin@complilens.local", "password": "admin123"})
    adm_token = r_adm.json()["access_token"]
    upd = client.patch(
        "/api/admin/settings",
        json={"min_blur_variance": 95.0},
        headers={"Authorization": f"Bearer {adm_token}"},
    )
    assert upd.status_code == 200 and upd.json()["min_blur_variance"] == 95.0
```

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest backend/tests/test_auth_admin.py -v`
  - Expected: FAIL (`ImportError`)

- [ ] **Step 3: Implement `app/auth.py`, `app/routers/auth.py`, and `app/routers/admin.py`**
  - Use `PyJWT` HS256 tokens (`sub`, `role`, `exp`) and `bcrypt` password verification.
  - Inactive users (`is_active=False`) get `401`/`403` on login and `/me`.
  - Admin user endpoint supports `GET /api/admin/users`, `POST /api/admin/users`, `PATCH /api/admin/users/{id}`.

- [ ] **Step 4: Run test to verify it passes and commit**
  - Run: `pytest backend/tests/test_auth_admin.py -v`
  - Expected: PASS
  - Commit: `feat: add JWT authentication, RBAC guards, and admin endpoints`

---

### Task 3: OpenCV Preprocessing, PDP Contour/Crop & Quality Metrics

**Files:**
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\vision\preprocess.py`
- Test: `C:\Users\Lenovo\Downloads\complilens\backend\tests\test_vision_pipeline.py`

**Interfaces:**
- Consumes: `bytes` image buffers
- Produces:
  - `PreprocessResult` dataclass (`enhanced_bgr: np.ndarray`, `original_bgr: np.ndarray`, `width: int`, `height: int`, `pdp_pixel_height: int`, `blur_score: float`, `contrast_score: float`)
  - `preprocess_image(image_bytes: bytes, crop_box: tuple[int, int, int, int] | None = None) -> PreprocessResult` (raises `ValueError` on corrupt/non-image bytes)
  - `draw_annotated_image(image_bytes: bytes, boxes: list[dict]) -> bytes` (returns PNG bytes with green/amber/red boxes + labels)

- [ ] **Step 1: Write the failing test `backend\tests\test_vision_pipeline.py`**
```python
def test_preprocess_contour_crop_blank_and_corrupt():
    from app.vision.preprocess import preprocess_image, draw_annotated_image
    # Synthetic 800x600 image with inner 400x300 package box + high-contrast text stripes
    # 1) Auto PDP contour finds ~300px pdp_pixel_height
    # 2) Explicit crop_box=(10, 10, 200, 250) sets pdp_pixel_height == 250
    # 3) Blank white 400x400 image returns blur_score == 0.0, contrast_score == 0.0 without ZeroDivisionError
    # 4) Invalid bytes b"not-an-image" raises ValueError
    # 5) draw_annotated_image returns valid PNG bytes starting with b"\x89PNG"
```

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest backend/tests/test_vision_pipeline.py -v`
  - Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `app/vision/preprocess.py`**
  - Decode with `cv2.imdecode`; raise `ValueError("Invalid or corrupt image")` if `None` or empty.
  - Cap max dimension at `2000px` proportionally.
  - If `crop_box` is given, clamp to bounds and set `pdp_pixel_height = crop_h`; else run Canny + `findContours` + `approxPolyDP` for largest quadrilateral `>= 20%` of frame area, falling back to `height`.
  - Compute Laplacian variance (`blur_score`) and grayscale std/RMS contrast (`contrast_score`), handling flat/blank images safely.
  - Apply CLAHE on L-channel (`LAB`) for `enhanced_bgr`.

- [ ] **Step 4: Run test to verify it passes and commit**
  - Run: `pytest backend/tests/test_vision_pipeline.py -v`
  - Expected: PASS
  - Commit: `feat: add OpenCV preprocessing, PDP contour detection, quality metrics, and bbox annotator`

---

### Task 4: Multilingual Auto-Detect OCR Engine & Offline Pack Downloader

**Files:**
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\scripts\download_ocr_packs.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\ocr\types.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\ocr\script_detector.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\ocr\engine.py`
- Test: `C:\Users\Lenovo\Downloads\complilens\backend\tests\test_ocr_engine.py`

**Interfaces:**
- Consumes: `PreprocessResult` (`app.vision.preprocess`), `get_settings` (`app.config`)
- Produces:
  - `OCRBox` dataclass (`text: str`, `bbox: tuple[int, int, int, int]`, `confidence: float`, `script: str`)
  - `OCRResult` dataclass (`boxes: list[OCRBox]`, `detected_languages: list[str]`, `avg_confidence: float`, `full_text: str`)
  - `ScriptDetector.detect_scripts(image_bgr: np.ndarray) -> list[str]`
  - `OCRManager.extract(image_bgr: np.ndarray, language_override: str | None = None) -> OCRResult` (uses `OrderedDict` LRU cache capped at `max_cached_models=2`)
  - `download_all_packs(cache_dir: Path) -> dict[str, str]` in `scripts/download_ocr_packs.py`

- [ ] **Step 1: Write the failing test `backend\tests\test_ocr_engine.py`**
```python
def test_ocr_manager_lru_eviction_and_multilingual_routing(tmp_path):
    from app.ocr.engine import OCRManager
    # Inject fake provider factories tracking load/eviction calls for en, hi, arabic, ch, ru
    # Verify:
    # 1) Auto-detect routes Devanagari -> 'hi', Arabic -> 'arabic', Cyrillic -> fallback provider
    # 2) Loading 'en', 'hi', then 'arabic' keeps only 2 heavy models in LRU cache
    # 3) language_override='arabic' bypasses script auto-detect
    # 4) Empty boxes return avg_confidence == 0.0 and full_text == ""
```

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest backend/tests/test_ocr_engine.py -v`
  - Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `types.py`, `script_detector.py`, `engine.py`, and `scripts/download_ocr_packs.py`**
  - `download_ocr_packs.py`: Pre-downloads PaddleOCR packs (`en`, `latin`, `hi`, `arabic`, `ch`) into `backend/ocr_cache/paddle/`, EasyOCR packs (`en`, `hi`, `ar`, `fr`, `de`, `es`, `ru`, `ja`, `ko`, `ch_sim`) into `backend/ocr_cache/easyocr/`, and Tesseract `tessdata_fast` + `osd` into `backend/ocr_cache/tessdata/` when `tesseract` is available.
  - `script_detector.py`: Uses Tesseract `--psm 0` OSD if `tesseract` binary is on PATH; otherwise runs a fast Unicode script probe (via Paddle/EasyOCR detection) + returns normalized script codes (`en`/`latin`, `hi`, `arabic`, `ch`, `cyrillic`, etc.).
  - `engine.py`: Thread-safe `OCRManager` with `OrderedDict` LRU cache (`max_models=2`), unified `OCRProvider` adapters (`PaddleOCRProvider`, `TesseractOCRProvider`, `EasyOCRProvider`), configurable factory injection for deterministic unit tests, and `offline_cache_dir` binding so runtime never unexpectedly downloads missing models.

- [ ] **Step 4: Run test to verify it passes and commit**
  - Run: `pytest backend/tests/test_ocr_engine.py -v`
  - Expected: PASS
  - Commit: `feat: add multilingual auto-detect OCR manager, LRU cache, and offline pack downloader`

---

### Task 5: Legal Metrology (Packaged Commodities) Rules, 2011 Engine

**Files:**
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\rules\keywords.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\rules\scoring.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\rules\evaluator.py`
- Test: `C:\Users\Lenovo\Downloads\complilens\backend\tests\test_rules_engine.py`

**Interfaces:**
- Consumes: `OCRBox` (`app.ocr.types`), `RuleConfig`, `SystemSettings` (`app.models`)
- Produces:
  - `PanelInput` dataclass (`panel_type: str`, `image_width: int`, `image_height: int`, `pdp_pixel_height: int`, `blur_score: float`, `contrast_score: float`, `ocr_boxes: list[OCRBox]`, `is_web_thumbnail: bool = False`)
  - `RuleEvaluation` dataclass (`rule_code`, `rule_name`, `status`, `severity`, `extracted_value`, `source_panel`, `bbox`, `estimated_font_mm`, `relative_font_pct`, `message`)
  - `EvaluationSummary` dataclass (`results: list[RuleEvaluation]`, `compliance_score: int`, `overall_status: str`, `avg_ocr_confidence: float`)
  - `evaluate_inspection(panels: list[PanelInput], listing_fields: dict[str, str] | None, product_name: str | None, package_width_cm: float | None, package_height_cm: float | None, rule_configs: list[RuleConfig], settings: SystemSettings) -> EvaluationSummary`
  - `recompute_from_declarations(...)` in `app.rules.scoring` (for manual verify/override recalculation)

- [ ] **Step 1: Write the failing test `backend\tests\test_rules_engine.py`**
```python
def test_full_compliant_package_and_edge_cases():
    # Covers:
    # 1) Fully compliant English label (all R-01..R-08 pass, calibrated 12x15cm PDP -> font_mm >= 4mm) -> score 100, status == "compliant"
    # 2) Missing MRP alone -> score 82, R-04 Critical -> status == "non_compliant" (forces non_compliant!)
    # 3) Expiry date ONLY ("Best Before 12/2027") without Mfg/Pkd date -> R-05 Critical ("non_compliant")
    # 4) Multilingual Hindi + Arabic declarations ("निर्माता ... 302001", "أقصى سعر ... INR 50 Incl. of all taxes", "शुद्ध वजन 200 ग्राम") -> R-01, R-03, R-04 pass
    # 5) Uncalibrated tiny font ratio (<1.5%) -> R-07 Warning (never Critical), status == "needs_review"
    # 6) Web thumbnail (width=320, height=320, is_web_thumbnail=True) -> R-07 "pass" with "N/A - web thumbnail"
    # 7) Multi-panel PDP check: MRP only on "back" panel when "pdp" exists -> R-08 Warning
```

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest backend/tests/test_rules_engine.py -v`
  - Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `keywords.py`, `scoring.py`, and `evaluator.py`**
  - Implement OCR noise normalizers (`Rs.`/`INR`/`₹` variants, common `O`/`0` in PINs/dates) and multilingual patterns for `R-01`..`R-06`.
  - Implement `R-07` targeting `R-03` (`Net Quantity`) and `R-04` (`MRP`) boxes against `pdp_pixel_height`, computing `relative_font_pct` and `estimated_font_mm` when `package_width_cm`/`package_height_cm` are provided, comparing against Schedule II (`<=50: 1.0`, `<=100: 2.0`, `<=500: 4.0`, `>500: 6.0` mm).
  - Implement `R-08` PDP placement check and `scoring.py` deterministic `non_compliant` / `needs_review` / `compliant` classifier.

- [ ] **Step 4: Run test to verify it passes and commit**
  - Run: `pytest backend/tests/test_rules_engine.py -v`
  - Expected: PASS
  - Commit: `feat: implement Legal Metrology Rules 2011 evaluation and scoring engine`

---

### Task 6: E-Commerce URL Scraper & Metadata/Image Extractor

**Files:**
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\scraper\url_inspector.py`
- Test: `C:\Users\Lenovo\Downloads\complilens\backend\tests\test_url_scraper.py`

**Interfaces:**
- Consumes: `httpx.Client` (injectable for tests)
- Produces:
  - `ScrapedListing` dataclass (`fetch_status: Literal["ok", "blocked", "error"]`, `reason: str | None`, `url: str`, `product_name: str | None`, `brand: str | None`, `listing_fields: dict[str, str]`, `downloaded_images: list[tuple[str, bytes]]`)
  - `inspect_product_url(url: str, client: httpx.Client | None = None) -> ScrapedListing`

- [ ] **Step 1: Write the failing test `backend\tests\test_url_scraper.py`**
```python
def test_url_scraper_jsonld_blocked_and_timeout():
    # Using httpx.MockTransport:
    # 1) Accessible HTML with schema.org/Product JSON-LD + spec table + 2 image URLs -> fetch_status == "ok", listing_fields has mrp, manufacturer, net_quantity; max 5 images downloaded
    # 2) HTTP 403 or CAPTCHA HTML ("Verify you are human" / "cf-challenge") -> fetch_status == "blocked", 0 images downloaded
    # 3) HTTP 429 or httpx.TimeoutException -> fetch_status == "blocked" / "error" gracefully without raising
```

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest backend/tests/test_url_scraper.py -v`
  - Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `app/scraper/url_inspector.py`**
  - Validate scheme (`http`/`https`), disallow local/private IP SSRF targets (`127.0.0.1`, `169.254.*`, `10.*`, `192.168.*`).
  - Detect 403/429/503/CAPTCHA markers immediately and return `fetch_status="blocked"`.
  - Extract `JSON-LD`, OpenGraph, and key-value HTML tables, then download up to 5 valid product image responses.

- [ ] **Step 4: Run test to verify it passes and commit**
  - Run: `pytest backend/tests/test_url_scraper.py -v`
  - Expected: PASS
  - Commit: `feat: add respectful e-commerce URL scraper with anti-bot detection`

---

### Task 7: Report Exporters (PDF, Editable DOCX, CSV)

**Files:**
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\exports\pdf_report.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\exports\docx_report.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\exports\csv_export.py`
- Test: `C:\Users\Lenovo\Downloads\complilens\backend\tests\test_exports.py`

**Interfaces:**
- Consumes: `Inspection`, `InspectionImage`, `DeclarationResult`, `User` (`app.models`), `StorageBackend` (`app.storage`)
- Produces:
  - `generate_pdf_report(inspection: Inspection, images: list[InspectionImage], results: list[DeclarationResult], inspector: User | None, storage: StorageBackend) -> bytes`
  - `generate_docx_report(inspection: Inspection, images: list[InspectionImage], results: list[DeclarationResult], inspector: User | None, storage: StorageBackend) -> bytes`
  - `generate_csv_export(rows: list[tuple[Inspection, list[DeclarationResult], User | None]]) -> bytes`

- [ ] **Step 1: Write the failing test `backend\tests\test_exports.py`**
```python
def test_pdf_docx_and_csv_generation(tmp_path):
    # Create synthetic Inspection + 1 annotated PNG + 1 evidence PNG + 8 DeclarationResults
    # Assert:
    # 1) generate_pdf_report starts with b"%PDF" and size > 1500 bytes
    # 2) generate_docx_report loads cleanly in docx.Document(BytesIO(...)) and contains reference_code + rule rows
    # 3) generate_csv_export parses via csv.DictReader with expected headers and score
```

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest backend/tests/test_exports.py -v`
  - Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `pdf_report.py`, `docx_report.py`, and `csv_export.py`**
  - Include Report ID, Timestamp, Inspector Name & Badge ID, Source Type, Detected Languages, Compliance Score & Status, Rule-by-Rule Table, Readability Table, Annotated Label Image, and Evidence Thumbnails (handling missing image files gracefully).

- [ ] **Step 4: Run test to verify it passes and commit**
  - Run: `pytest backend/tests/test_exports.py -v`
  - Expected: PASS
  - Commit: `feat: implement PDF, editable DOCX, and CSV compliance report exporters`

---

### Task 8: Inspections, Evidence, Verification, Dashboard API & `main.py`

**Files:**
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\routers\inspections.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\routers\dashboard.py`
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\app\main.py`
- Modify: `C:\Users\Lenovo\Downloads\complilens\backend\tests\conftest.py`
- Test: `C:\Users\Lenovo\Downloads\complilens\backend\tests\test_inspections_api.py`

**Interfaces:**
- Consumes: `auth`, `vision.preprocess`, `ocr.engine`, `rules.evaluator`, `rules.scoring`, `scraper.url_inspector`, `exports.*`, `storage`, `db`, `seed`
- Produces:
  - FastAPI app in `app.main` (`/api/health`, `/api/media/{path}`, all routers, lifespan `init_db` + `seed_initial_data`)
  - Endpoints:
    - `POST /api/inspections/scan-images`
    - `POST /api/inspections/scan-url`
    - `POST /api/inspections/scan-hybrid`
    - `POST /api/inspections/{id}/evidence`
    - `PATCH /api/inspections/{id}/verify`
    - `GET /api/inspections`, `GET /api/inspections/{id}`, `GET /api/inspections/{id}/export`, `GET /api/inspections/export/csv`
    - `GET /api/dashboard/stats`

- [ ] **Step 1: Write the failing test `backend\tests\test_inspections_api.py`**
```python
def test_scan_blocked_url_hybrid_verify_rbac_and_corrupt_upload(client, monkeypatch):
    # 1) Corrupt upload bytes to /api/inspections/scan-images -> 400
    # 2) Valid package PNG upload -> 201, returns score, status, annotated_url, detected_languages
    # 3) Blocked URL via mocked scraper -> 200 with fetch_status == "blocked" and NO DB row added
    # 4) Fallback submit to /api/inspections/scan-hybrid -> 201 with source_type == "hybrid"
    # 5) Second Inspector user can GET /api/inspections/{id} (200) but gets 403 on PATCH .../verify and POST .../evidence
    # 6) Owner Inspector PATCH .../verify recomputes score/status deterministically
    # 7) Export PDF/DOCX/CSV return 200 with proper Content-Type
    # 8) GET /api/dashboard/stats returns totals and violation_breakdown
```

- [ ] **Step 2: Run test to verify it fails**
  - Run: `pytest backend/tests/test_inspections_api.py -v`
  - Expected: FAIL (`ImportError`)

- [ ] **Step 3: Implement `inspections.py`, `dashboard.py`, and `main.py`**
  - Update `tests/conftest.py` to supply an in-memory/temp SQLite engine, temp `LocalStorageBackend`, and lightweight mocked `OCRManager` dependency override so API tests run in `< 2s`.
  - Enforce `ensure_owner_or_admin` on `verify` and `evidence`, shared read on `GET` routes, and clean HTTP `400` on invalid image payloads.

- [ ] **Step 4: Run full backend test suite to verify it passes and commit**
  - Run: `pytest backend/tests -v`
  - Expected: All 8 test modules PASS
  - Commit: `feat: wire inspection, hybrid fallback, evidence, export, and dashboard endpoints`

---

### Task 9: Next.js Responsive Frontend

**Files:**
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\package.json` (plus `tsconfig.json`, `next.config.ts`, `postcss.config.mjs`)
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\lib\api.ts`
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\lib\auth.tsx`
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\components\Navbar.tsx`
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\components\BBoxCanvas.tsx`
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\components\StatusBadge.tsx`
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\app\layout.tsx`
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\app\login\page.tsx`
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\app\page.tsx`
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\app\scan\page.tsx`
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\app\inspections\[id]\page.tsx`
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\app\repository\page.tsx`
- Create: `C:\Users\Lenovo\Downloads\complilens\frontend\src\app\admin\page.tsx`

**Interfaces:**
- Consumes: Backend REST endpoints (`/api/auth/*`, `/api/inspections/*`, `/api/dashboard/stats`, `/api/admin/*`) via `NEXT_PUBLIC_API_URL` (default `http://127.0.0.1:8000`).
- Produces: Complete mobile-responsive enforcement web portal matching Spec §5.5.

- [ ] **Step 1: Scaffold Next.js App Router + Tailwind CSS + Recharts + Lucide Icons in `frontend/`**
  - Configure `next.config.ts` (`images: { unoptimized: true }`) and `.env.local` example.

- [ ] **Step 2: Implement typed API client (`lib/api.ts`), AuthProvider (`lib/auth.tsx`), and shared UI (`Navbar`, `StatusBadge`, `BBoxCanvas`)**
  - `BBoxCanvas`: Renders scanned label image with toggleable color-coded bounding boxes (`pass`/`warning`/`fail`) and hover tooltips.

- [ ] **Step 3: Build `/login` and `/` Dashboard pages**
  - `/login`: Standard email/password form + 1-click demo quick-fill buttons for `Inspector` and `Admin`.
  - `/`: KPI cards, Recharts violation bar chart, recent inspections table, optional "My Scans Only" toggle.

- [ ] **Step 4: Build `/scan` (Image/Camera + URL + Automatic Blocked-URL Fallback) and `/inspections/[id]`**
  - `/scan` Tab 1: Multi-panel upload (`PDP / Front`, `Back`, `Side`, `Evidence`), mobile `<input capture="environment">` camera support, interactive optional PDP crop box, optional `width_cm × height_cm`, language selector (`Auto-Detect` default + explicit overrides).
  - `/scan` Tab 2: E-Commerce URL input; automatically reveals screenshot dropzone + listing text box submitting to `/api/inspections/scan-hybrid` when `fetch_status === "blocked"`.
  - `/inspections/[id]`: Interactive `BBoxCanvas` + panel switcher + detected languages badge + evidence uploader + inline rule "Verify / Edit" modal (disabled if non-owner Inspector) + **Export PDF** & **Export DOCX** download buttons.

- [ ] **Step 5: Build `/repository` and `/admin` pages, then build-check**
  - `/repository`: Search bar, filters (`status`, `source_type`, `rule_code`, `language`, `mine_only`), bulk **Export CSV**.
  - `/admin`: User creation/toggle, per-rule penalty weights, global readability thresholds (`min_blur_variance`, `min_contrast_score`, `min_font_ratio_pct`, `min_ocr_confidence`).
  - Run: `npm run build` and `npm run lint` in `frontend/`.
  - Expected: Production Next.js build succeeds with 0 TypeScript or ESLint errors.
  - Commit: `feat: build Next.js enforcement dashboard, scanner, bbox viewer, repository, and admin UI`

---

### Task 10: Docker, Architecture/Deployment Docs & End-to-End Verification

**Files:**
- Create: `C:\Users\Lenovo\Downloads\complilens\backend\Dockerfile`
- Create: `C:\Users\Lenovo\Downloads\complilens\docker-compose.yml`
- Create: `C:\Users\Lenovo\Downloads\complilens\docs\architecture-and-deployment.md`
- Create: `C:\Users\Lenovo\Downloads\complilens\README.md`

**Interfaces:**
- Consumes: Working `backend/` and `frontend/` apps.
- Produces: Hugging Face Spaces ready `Dockerfile` (installs `tesseract-ocr` + pre-downloads all OCR packs), local `docker-compose.yml`, complete SIH26034 architecture & ₹0 deployment documentation.

- [ ] **Step 1: Write `backend/Dockerfile`, `docker-compose.yml`, `README.md`, and `docs/architecture-and-deployment.md`**
  - `Dockerfile` exposes port `7860` (Hugging Face Spaces standard), installs `tesseract-ocr` + `tesseract-ocr-osd` + system libs (`libgl1`, `libglib2.0-0`), installs `requirements.txt`, and executes `python scripts/download_ocr_packs.py` during build so all packs are baked in offline.
  - `docs/architecture-and-deployment.md` documents system architecture, ER diagram, rule engine logic, multilingual OCR pipeline, local 2-command run, and Vercel + HF Spaces + Supabase ₹0 deployment steps.

- [ ] **Step 2: Run full end-to-end verification**
  - Run `pytest backend/tests -v` -> Expected: all tests PASS.
  - Run `npm run build` in `frontend/` -> Expected: exit code 0.
  - Start FastAPI backend (`uvicorn app.main:app`) and Next.js frontend in a verification command, probe `GET /api/health`, `POST /api/auth/login`, `GET /api/dashboard/stats`, and `GET http://127.0.0.1:3000/login` -> Expected: HTTP 200 on all probes.

- [ ] **Step 3: Commit final documentation and verification**
  - Commit: `docs: add Dockerfile, compose config, and SIH26034 architecture/deployment guide`
