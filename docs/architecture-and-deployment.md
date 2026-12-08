# CompliLens (SIH26034) — Architecture & ₹0 Deployment Framework

## 1. Software Architecture

CompliLens is a decoupled full-stack Legal Metrology (Packaged Commodities) Rules, 2011 compliance platform built with **zero paid dependencies**:

- **Frontend (`frontend/`):** Next.js 15 App Router, TypeScript, Tailwind CSS, and Recharts. Supports desktop and mobile browser camera capture, interactive bounding-box overlays (`Rule Boxes` & `Raw OCR`), blocked e-commerce fallback UX, shared searchable repository, and Admin tuning console.
- **Backend (`backend/`):** Python 3.12 + FastAPI + SQLModel.
  - **Vision (`app/vision/preprocess.py`):** OpenCV image decoding, max-2000px proportional resize, largest-quadrilateral PDP contour detection (or user crop box), Laplacian blur variance, RMS contrast scoring, CLAHE enhancement, and annotated PNG rendering.
  - **Multilingual Auto-Detect OCR (`app/ocr/`):** Script auto-detection (`ScriptDetector`) routing to bounded LRU-cached (max 2 models in RAM) **RapidOCR (PP-OCRv4 ONNX)**, **EasyOCR**, and **Tesseract** models pre-cached offline in `backend/ocr_cache/` via `scripts/download_ocr_packs.py`.
  - **E-Commerce URL Inspector (`app/scraper/url_inspector.py`):** Respectful `httpx` fetcher with SSRF protection, JSON-LD `Product` schema, OpenGraph, and HTML spec table extraction + up to 5 product images. HTTP 403/429/CAPTCHA responses immediately return `fetch_status: "blocked"` (no bypass) and trigger the `scan-hybrid` screenshot/text fallback flow.
  - **Legal Metrology 2011 Rule Engine (`app/rules/`):** Evaluates `R-01`..`R-08` across English, Hindi/Devanagari, Arabic, and Latin/European declarations, including Rule 7 / Schedule II calibrated millimeter checks (`width_cm × height_cm`), relative font-height ratios, PDP placement, and deterministic `compliant` / `needs_review` / `non_compliant` classification.
  - **Exporters (`app/exports/`):** ReportLab PDF, editable Word `.docx` (`python-docx`), and bulk UTF-8 CSV.
  - **Storage (`app/storage.py`):** `StorageBackend` abstraction supporting local disk (`uploads/`) by default and optional Supabase Storage for persistent cloud deployments.

---

## 2. Database Entity Overview

- `users` (`id`, `name`, `email`, `password_hash`, `role` [`inspector`|`admin`], `badge_id`, `is_active`)
- `inspections` (`id`, `reference_code`, `inspector_id`, `source_type`, `source_url`, `fetch_status`, `product_name`, `brand`, `category`, `package_width_cm`, `package_height_cm`, `compliance_score`, `status`, `inspector_notes`)
- `inspection_images` (`id`, `inspection_id`, `panel_type`, `file_path`, `annotated_path`, `detected_languages_json`, `pdp_pixel_height`, `blur_score`, `contrast_score`, `ocr_raw_json`)
- `declaration_results` (`id`, `inspection_id`, `rule_code`, `rule_name`, `status`, `severity`, `extracted_value`, `verified_value`, `source_panel`, `bbox_json`, `estimated_font_mm`, `relative_font_pct`, `message`, `is_manually_overridden`)
- `rule_configs` (`rule_code`, `weight_critical`, `weight_warning`, `is_enabled`)
- `system_settings` (`min_blur_variance`, `min_contrast_score`, `min_font_ratio_pct`, `min_ocr_confidence`)

---

## 3. Local Development (2 Commands, ₹0)

### Pre-download Multilingual OCR Packs (Run Once)
```powershell
cd backend
.\.venv\Scripts\python.exe scripts\download_ocr_packs.py
```

### Start Backend
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### Start Frontend
```powershell
cd frontend
npm run dev
```

Open `http://127.0.0.1:3000`. Seeded demo accounts:
- **Inspector:** `inspector@complilens.local` / `inspector123`
- **Admin:** `admin@complilens.local` / `admin123`

---

## 4. Free Cloud Deployment (₹0 Stack)

1. **Database (Free PostgreSQL):** Create a free project on **Supabase** or **Neon** and copy the PostgreSQL `DATABASE_URL`.
2. **Media Persistence (Optional Free Storage):** Create a public/authenticated bucket `complilens-media` in Supabase Storage and set `STORAGE_BACKEND=supabase`, `SUPABASE_URL`, and `SUPABASE_SERVICE_KEY`.
3. **Backend (Hugging Face Spaces — 16 GB RAM Free Docker Tier):**
   - Create a Docker Space and push `backend/` (`Dockerfile` installs `tesseract-ocr` + pre-caches all multilingual OCR packs during build and serves FastAPI on port `7860`).
   - Configure Space Secrets: `DATABASE_URL`, `JWT_SECRET`, `CORS_ORIGINS=https://<your-vercel-app>.vercel.app`.
4. **Frontend (Vercel Free Tier):**
   - Import `frontend/` into Vercel and set `NEXT_PUBLIC_API_URL=https://<your-hf-space>.hf.space`.
