# SIH26034 Design Document: CompliLens — Legal Metrology Compliance Platform

**Date:** 2026-12-08  
**Problem Statement:** SIH26034 (Ministry of Consumer Affairs, Food & Public Distribution — Department of Consumer Affairs)  
**Target Budget:** ₹0 (100% open-source tools, local dev + free-tier deployment)  
**Target Project Path:** `C:\Users\Lenovo\Downloads\complilens`

---

## 1. Intent & Why

Manual inspection of packaged commodities sold across retail stores, supermarkets, and e-commerce platforms against the **Legal Metrology Act, 2009** and **Legal Metrology (Packaged Commodities) Rules, 2011** is slow and error-prone. Enforcement officials and compliance auditors need an automated, user-friendly software system that scans package photos and e-commerce listings, extracts mandatory declarations (across English, Hindi, Arabic, Latin, and other international scripts), checks completeness, formatting, placement, and font readability, stores audit history with evidence, and generates official digital reports.

Because this is a ₹0 project competing alongside other SIH26034 submissions, the solution avoids paid APIs/cloud dependencies while delivering higher technical depth (OpenCV preprocessing, multilingual auto-detect OCR with local cached packs, font-size/readability scoring, interactive bounding-box overlays, and editable DOCX/CSV + PDF reports).

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
1. **Dual-Mode Inspection:**
   - **Package Image Scan:** Upload or mobile-browser camera capture of multiple package faces (`PDP / Front`, `Back`, `Side`, `Evidence`) with optional PDP crop framing.
   - **E-Commerce URL Check:** Paste a product listing URL to extract publicly accessible listing metadata, text declarations, and product images, running both text-rule checks and OCR on fetched images—with automatic screenshot/pasted-text fallback if blocked.
2. **Multilingual Auto-Detect OCR (Pre-Downloaded Local Packs):**
   - Automatically detect label script/language (English, Latin/European, Hindi/Devanagari, Arabic, CJK, Cyrillic, etc.) using local script detection and route to pre-downloaded local OCR models (zero runtime internet required once setup runs).
3. **Mandatory Declaration Extraction & Rule Engine (Rules, 2011):**
   Extract and validate presence, format, and completeness of:
   - Name & complete address of Manufacturer / Packer / Importer (including PIN/postal code check)
   - Common / Generic name of the commodity
   - Net Quantity in standard prescribed units (`g`, `kg`, `ml`, `L`, `m`, `N` / `U`)
   - Maximum Retail Price (`MRP ₹ ... (Incl. of all taxes)` format, flagging missing tax-inclusive phrasing or conflicting prices)
   - Month & Year of manufacture / packing / import (distinct from expiry/best-before dates)
   - Consumer Care details (contact name/office, address, telephone/toll-free or email)
4. **Font Size, Placement & Readability Analysis:**
   - Measure text readability via Laplacian blur score, foreground/background contrast ratio, and OCR confidence.
   - Measure relative declaration height (bounding-box height relative to detected/cropped PDP panel height) automatically on every scan for `MRP` and `Net Quantity`.
   - Support optional physical package dimension entry (`width_cm × height_cm`) to estimate physical millimeter height and compare against **Rule 7 / Schedule II** thresholds based on PDP area.
   - Track placement (`PDP / Front` vs `Secondary` tags) to verify `MRP` and `Net Quantity` visibility on the Principal Display Panel.
5. **Compliance Scoring & Interactive Review:**
   - Produce a weighted `0–100` compliance score and deterministic status (`Compliant`, `Needs Review`, `Non-Compliant`) with violation severity (`Critical`, `Warning`, `Pass`).
   - Render interactive bounding-box overlays on scanned images showing detected fields and flagged items, allowing inspectors to verify or annotate findings.
6. **Shared Repository, Search & RBAC:**
   - Role-based authentication with two roles:
     - `Inspector`: create scans, search/view/export all repository inspections, and edit/verify/attach evidence to **own** inspections.
     - `Admin`: all Inspector permissions + edit any inspection, manage users, and configure rule weights & global readability thresholds.
7. **Digital Reports (PDF + Editable):**
   - One-click **PDF** compliance report (summary, rule checklist, annotated label image, attached evidence photos, inspector signature block).
   - Editable **DOCX** (Word) report with the same structured findings + **CSV** bulk export of inspection records.
8. **Architecture & Deployment Documentation:**
   - Complete technical documentation describing system architecture, APIs, database schema, rule engine, and ₹0 deployment framework.

### Non-Goals
- Direct integration with live restricted government portals or private e-commerce partner APIs.
- Bypassing CAPTCHAs, anti-bot walls (e.g., Cloudflare/login gates), or scraping protected pages; blocked URLs fall back cleanly to inspector-uploaded screenshots or pasted listing text.
- Native iOS/Android mobile app binaries (delivered as a mobile-responsive web application supporting mobile browser camera capture).
- Claiming exact millimeter font measurement from an uncalibrated 2D photo without package dimensions.

### Anti-Goals
- Using any paid API (OpenAI, Google Cloud Vision, Google Maps, paid SMS/cloud storage) that violates ₹0 operation.
- Downloading huge OCR models unpredictably at request time or keeping all language models resident simultaneously in RAM (risking OOM on free hosting).
- Silently passing blurry/unreadable images or allowing a product missing a mandatory Critical declaration (e.g., MRP) to be marked `Compliant`.
- Fabricating missing declaration text when OCR fails to detect it.

---

## 3. Constraints

- **Cost:** Strictly ₹0 using open-source packages, local SQLite (dev) / free-tier PostgreSQL (prod), and free hosting (Vercel + Hugging Face Spaces 16 GB RAM Docker tier, or local execution).
- **Offline-Ready OCR Packs:** All selected PaddleOCR + Tesseract language packs must be downloaded upfront by a setup script / Docker build step and cached locally—never fetched ad-hoc during live inspection requests.
- **Legal/Safety:** E-commerce URL fetcher must respect HTTP status codes and anti-bot blocks—never circumvent CAPTCHAs or access controls.
- **Target Location:** `C:\Users\Lenovo\Downloads\complilens`.

---

## 4. Approaches Considered

### Approach 1 (Selected): Decoupled Modern Web App — Next.js + Python FastAPI + OpenCV/PaddleOCR+Tesseract
- **Architecture:** Next.js (React + Tailwind CSS) responsive frontend communicating via REST JSON APIs with a Python FastAPI backend running OpenCV, multilingual PaddleOCR + Tesseract OSD/fallback, `httpx` + `BeautifulSoup`/`extruct` URL parser, rule validation engine, and ReportLab/python-docx exporters.
- **Pros:** Evaluator-ready UI, smooth mobile-browser camera capture, interactive bounding-box viewer, best-in-class multilingual OCR accuracy with local cached packs, clean separation of concerns, ₹0 deployable on Vercel + Hugging Face Spaces (16 GB RAM Docker).
- **Cons:** Two services to run/configure instead of one monolith.
- **Why Selected:** Strongest technical differentiation and multilingual OCR support while staying 100% free.

### Approach 2: All-Python Monolith — Streamlit + PaddleOCR + SQLite
- **Pros:** Single-command startup and rapid Python prototyping.
- **Cons:** Weak custom RBAC UX, clunky mobile camera capture, limited interactive image annotation overlays, and basic dashboard aesthetics.

### Approach 3: All-JavaScript Full-Stack — Next.js + Tesseract.js + Cheerio
- **Pros:** Single JS/TS deployment on Vercel.
- **Cons:** Browser-side `Tesseract.js` performs poorly on curved, multi-font, glossy retail wrappers, struggles with multiple pre-cached heavy language packs in browser memory, and lacks OpenCV preprocessing and native DOCX generation.

---

## 5. System Architecture & Design

### 5.1 High-Level Topology

```text
+-----------------------------------+        REST / JWT        +------------------------------------------+
|       Next.js Web App (UI)        | <----------------------> |           FastAPI Backend (API)          |
|  - Responsive Desktop & Mobile    |   multipart / JSON /     |  - Auth & RBAC (JWT + bcrypt)            |
|  - Camera / Multi-Image Upload    |   binary file downloads  |  - OpenCV Preprocessor + Quality Check   |
|  - Optional PDP Crop Framing      |                          |  - Multilingual Auto-Detect OCR Engine   |
|  - E-Commerce URL & Fallback UI   |                          |    (PaddleOCR + Tesseract OSD/Fallback)  |
|  - Interactive BBox Canvas        |                          |  - URL Extractor (httpx + JSON-LD/BS4)   |
|  - Shared Repository & Dashboard  |                          |  - Legal Metrology 2011 Rule Engine      |
+-----------------------------------+                          |  - Report Exporter (PDF / DOCX / CSV)    |
                                                               +---------------------+--------------------+
                                                                                     |
                                                                     +---------------+---------------+
                                                                     |                               |
                                                                     v                               v
                                                          +--------------------+          +--------------------+
                                                          | SQLite / Postgres  |          | StorageBackend     |
                                                          | (SQLModel/SQLite)  |          | Local Disk (default)
                                                          +--------------------+          | or Supabase Storage|
                                                                                          +--------------------+
```

### 5.2 Core Pipelines

#### A. Image Scan, Quality Check & Multilingual Auto-Detect OCR Pipeline
1. **Input & Optional PDP Framing:**
   - Inspector uploads 1+ package images (tagged as `PDP / Front`, `Back`, `Side`, `Screenshot`, or `Evidence`), optionally enters `product_name`, `brand`, `category` (metadata/filter), and optional physical PDP dimensions (`width_cm`, `height_cm`), and can optionally adjust a PDP crop rectangle in the UI.
2. **OpenCV Preprocessing & PDP Contour Mapping *(builder call)*:**
   - Resize large images while preserving aspect ratio (max edge `2000px`).
   - If the user provided a manual crop box, use that region as the PDP frame; otherwise attempt OpenCV largest-quadrilateral package contour detection (falling back to full-frame image if no clear package border is found). Store `pdp_pixel_height` for `R-07`.
   - Compute image quality metrics:
     - **Sharpness:** Variance of Laplacian (`blur_score`).
     - **Contrast:** Local RMS contrast around text regions (`contrast_score`).
   - Produce an enhanced variant (CLAHE contrast normalization + gentle sharpening) for OCR while keeping the original image for display/evidence.
3. **Multilingual Script Auto-Detection & Pre-Downloaded OCR Packs:**
   - **Setup Script (`backend/scripts/download_ocr_packs.py`) & Docker Build Step:** Pre-downloads and caches offline models into `backend/ocr_cache/` (PaddleOCR models for `en`, `latin`, `hi` [Devanagari], `arabic`, `ch` [CJK]) plus Tesseract `osd` and `tessdata_fast` packs (`eng`, `hin`, `ara`, `fra`, `deu`, `spa`, `por`, `rus`, `chi_sim`, `jpn`, `kor`).
   - **Auto-Detection Flow:**
     1. Run fast script/orientation detection (`tesseract --psm 0` OSD + quick initial `latin`/`en` pass if needed) to detect script(s) present on the label (e.g., `Latin`, `Devanagari`, `Arabic`, `Han`, `Cyrillic`).
     2. Route to the matching **cached PaddleOCR model** (`en`/`latin`, `hi`, `arabic`, `ch`)—using an **LRU cache (max 2 models resident in RAM at once)** so memory stays safe on free-tier hosting while loading instantly from local disk.
     3. For scripts outside PaddleOCR's active loaded packs (e.g., Cyrillic, Japanese, Korean, or mixed European diacritics), invoke **Tesseract** with the corresponding pre-downloaded `tessdata_fast` pack via the unified `OCRProvider` interface.
     4. Record `detected_languages` on each `InspectionImage`, and allow the inspector to re-run with an explicit language override if desired.
   - Output unified normalized items: `{ text, bbox: [x, y, w, h], confidence, script }`.

#### B. E-Commerce URL Inspection Pipeline
1. Inspector pastes a product URL (plus optional product category/notes).
2. Backend fetches the page via `httpx` with standard browser headers and strict timeout (`15s`).
3. **Anti-Bot / Access Check *(builder call)*:**
   - If HTTP status is `403`, `429`, `503` challenge, or CAPTCHA/bot-wall markers appear, **stop immediately** (no bypass attempts) and return `{ fetch_status: "blocked", reason, url }` **without persisting a partial DB record**.
   - Frontend automatically opens the **Blocked-URL Fallback Form** right below, allowing the inspector to upload product screenshots and/or paste listing text, which submits to `POST /api/inspections/scan-hybrid` to create one complete `hybrid` inspection.
4. **Metadata & Content Extraction (when accessible):**
   - Parse `JSON-LD` (`schema.org/Product`), OpenGraph tags, and structured specification tables (`Manufacturer`, `Packer`, `Importer`, `Net Quantity`, `MRP`, `Country of Origin`, `Customer Care`, `Weight/Volume`).
   - Download up to 5 main product images into storage and run the **Image Scan Pipeline** on them.
   - **Tagging & Thumbnail Policy *(builder call)*:** Auto-tag downloaded image #1 as `PDP / Front` and images #2–#5 as `Secondary` for `R-08`. If a downloaded e-commerce image is a low-res web thumbnail (`max(width, height) < 500px`), mark `R-07` readability/font check on that image as `N/A - web thumbnail` (`Pass` with advisory note) rather than triggering false-positive blur failures.
   - Merge listing text fields + image OCR findings into a unified declaration map, recording source (`Listing Text` vs `Label Image OCR`) and flagging price/quantity mismatches.

#### C. Legal Metrology (Packaged Commodities) Rules, 2011 Engine
- **Universal Ruleset + Multilingual Keyword Matching:** `category` is stored as structured metadata for filtering and reporting, evaluated against one unified Legal Metrology (Packaged Commodities) Rules, 2011 ruleset equipped with multilingual keyword/unit dictionaries (English, Hindi/Devanagari, Arabic, and major Latin languages) and currency/SI unit normalization.

| Rule ID | Declaration | Validation Logic | Failure Severity |
| :--- | :--- | :--- | :--- |
| `R-01` | **Manufacturer / Packer / Importer** | Multilingual keywords (`Mfd by`, `Manufactured by`, `Packed by`, `Marketed by`, `Imported by`, Hindi `निर्माता`/`पैकर`, Arabic `صنع في`/`المستورد`) + non-empty name + address with postal/6-digit Indian PIN code check. | `Critical` (missing) / `Warning` (incomplete address/PIN) |
| `R-02` | **Generic / Common Name** | Detects product/generic name or descriptor; cross-checks against entered/listing title if provided. | `Warning` |
| `R-03` | **Net Quantity** | Standard SI/prescribed units (`g`, `kg`, `ml`, `L`, `cm`, `m`, `N`, `U`, plus localized units like `ग्राम`, `मिली`, `مل`, `جم`). Flags non-standard units (`oz`, `lb`) lacking metric equivalent. | `Critical` |
| `R-04` | **Maximum Retail Price (MRP)** | Detects `MRP`, `Max. Retail Price`, `अधिकतम खुदरा मूल्य`, `₹`/`Rs.`/`INR` + numeric amount + tax-inclusive clause (`Incl. of all taxes`). Flags missing tax clause or listing-vs-label price mismatch. | `Critical` |
| `R-05` | **Month & Year of Mfg / Pkg / Import** | Detects `Mfg`, `Pkd`, `Packed`, `Imported`, `निर्माण` date patterns (`MM/YYYY`, `MMM YYYY`, `DD/MM/YYYY`). Distinguishes from `Best Before` / `Exp` so expiry-only labels are flagged. | `Critical` |
| `R-06` | **Consumer Care Details** | Detects `Consumer Care`, `Customer Care`, `Helpline`, `ग्राहक सेवा`, phone (`1800...` / 10-digit) or `@` email + address. | `Critical` (missing) / `Warning` (partial) |
| `R-07` | **Font Size & Readability** | Targets `MRP` (`R-04`) and `Net Quantity` (`R-03`) bounding boxes + overall image quality (`blur_score`, `contrast_score`, `ocr_confidence`). Checks `relative_font_pct = bbox_h / pdp_pixel_height * 100`. If `width_cm × height_cm` is provided, computes `estimated_font_mm = (bbox_h / pdp_pixel_height) * height_cm * 10` against Rule 7 / Schedule II thresholds (`≤50 cm²: 1mm`, `50–100 cm²: 2mm`, `100–500 cm²: 4mm`, `>500 cm²: 6mm`). | `Critical` (calibrated mm below Schedule II threshold) / `Warning` (uncalibrated ratio `<1.5%`, blur `< min_blur_variance`, or low contrast) |
| `R-08` | **PDP Placement Check** | Verifies `Net Quantity` and `MRP` appear on `PDP / Front` when multiple faces (or listing + back images) are present. | `Warning` |

- **Scoring & Deterministic Status Mapping *(builder call)*:**
  - `compliance_score`: Starts at `100`; deducts per-rule `weight_critical` (default `18`) for each `Critical` failure and `weight_warning` (default `7`) for each `Warning`, clamped to `[0, 100]`.
  - Overall `status`:
    - `non_compliant`: if **any** rule has `severity == "critical"` (regardless of score, because missing mandatory declarations are statutory violations).
    - `needs_review`: if `0` Critical failures AND (`>= 1` Warning OR `avg_ocr_confidence < min_ocr_confidence` [default `0.65`]).
    - `compliant`: if `0` Critical failures, `0` Warnings, and acceptable readability/OCR confidence.
- **Manual Override / Verification:** Inspectors (on their own scans) and Admins can confirm or edit extracted values with an audit note, preserving `ocr_raw_json` and recalculating score and status deterministically.

#### D. Report Generation
- **PDF (`ReportLab`):** Official Compliance Inspection Report containing Report ID, Timestamp, Inspector Name & Badge ID, Source Type, Detected Languages, Overall Score & Status, Annotated Label Image (`Green = Pass`, `Amber = Warning`, `Red = Critical`), Rule-by-Rule Table, Font Size & Readability Table, and Evidence Thumbnails.
- **Editable DOCX (`python-docx`):** Mirrors all PDF sections in editable Word tables so officers can append legal notices or remarks.
- **CSV:** Export filtered repository inspections and violation summaries.

---

### 5.3 Storage & Database Schema

#### Media Storage Abstraction *(builder call)*
- Implement a `StorageBackend` interface:
  - **Default (`local`):** Saves original, annotated, and evidence images under `backend/uploads/` (zero setup for local dev).
  - **Optional Cloud (`supabase`):** Activated via env vars (`SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SUPABASE_BUCKET`) so images survive container restarts when hosted on Hugging Face Spaces.

#### Database Tables (`SQLModel` / `SQLite` dev / `PostgreSQL` prod)
- **`users`**: `id`, `name`, `email` (unique), `password_hash`, `role` (`inspector` | `admin`), `badge_id`, `is_active`, `created_at`
- **`inspections`**: `id`, `reference_code`, `inspector_id` (FK), `source_type` (`image` | `url` | `hybrid`), `source_url`, `fetch_status`, `product_name`, `brand`, `category`, `package_width_cm`, `package_height_cm`, `compliance_score`, `status` (`compliant` | `needs_review` | `non_compliant`), `inspector_notes`, `created_at`, `updated_at`
- **`inspection_images`**: `id`, `inspection_id` (FK), `panel_type` (`pdp` | `back` | `side` | `screenshot` | `evidence`), `file_path`, `annotated_path`, `detected_languages_json`, `pdp_pixel_height`, `blur_score`, `contrast_score`, `ocr_raw_json`, `created_at`
- **`declaration_results`**: `id`, `inspection_id` (FK), `rule_code` (`R-01`..`R-08`), `rule_name`, `status` (`pass` | `warning` | `fail`), `severity` (`pass` | `warning` | `critical`), `extracted_value`, `verified_value`, `source_panel`, `bbox_json`, `estimated_font_mm`, `relative_font_pct`, `message`, `is_manually_overridden`
- **`rule_configs`** *(Admin editable per rule)*: `id`, `rule_code`, `weight_critical`, `weight_warning`, `is_enabled`, `updated_by`, `updated_at`
- **`system_settings`** *(Admin editable global thresholds)*: `id`, `min_blur_variance` (default `80.0`), `min_contrast_score` (default `25.0`), `min_font_ratio_pct` (default `1.5`), `min_ocr_confidence` (default `0.65`), `updated_by`, `updated_at`

---

### 5.4 Key API Endpoints & Access Control

- `POST /api/auth/login`, `GET /api/auth/me` *(Admin creates additional users via `/api/admin/users`; first run seeds demo `Admin` and `Inspector` accounts with realistic sample inspections owned by the demo Inspector)*
- `POST /api/inspections/scan-images` — multipart upload of package images + optional crop box / dimensions + metadata + evidence
- `POST /api/inspections/scan-url` — scrape accessible listing + OCR downloaded images (returns `fetch_status: "blocked"` without saving if blocked)
- `POST /api/inspections/scan-hybrid` — create a `hybrid` inspection from URL + uploaded screenshots + pasted listing text
- `POST /api/inspections/{id}/evidence` — attach evidence photos (`Inspector` owner or `Admin`)
- `PATCH /api/inspections/{id}/verify` — update dimensions / manually verify declarations & recompute score/status (`Inspector` owner or `Admin`)
- `GET /api/inspections` — search (`q`), filter (`status`, `source_type`, `rule_code`, `language`, `date_from`, `date_to`, `mine_only`), paginate (`Inspector` & `Admin` can view all)
- `GET /api/inspections/{id}` — full detail (`Inspector` & `Admin`)
- `GET /api/inspections/{id}/export?format=pdf|docx` & `GET /api/inspections/export/csv` — download reports (`Inspector` & `Admin`)
- `GET /api/dashboard/stats` — KPI summary, violation distribution, compliance trend (`Inspector` & `Admin`, with optional `mine_only` toggle)
- `GET/POST/PATCH /api/admin/users`, `GET/PATCH /api/admin/rules`, `GET/PATCH /api/admin/settings` — `Admin` only

---

### 5.5 UI Pages & Key Flows

1. **`/login`:** Role-based JWT sign-in with seeded demo quick-fill buttons (`Inspector` & `Admin`).
2. **`/` (Dashboard):** KPI cards (Total Scans, Compliance Rate %, Critical Violations, Needs Review), Violation Breakdown chart, Recent Inspections table.
3. **`/scan` (New Inspection):**
   - Tab 1: **Package Image Scanner** (drag-and-drop + mobile camera capture per panel `PDP / Back / Side`, optional PDP crop box & `width_cm × height_cm`, optional language override [default `Auto-Detect`], evidence upload).
   - Tab 2: **E-Commerce URL Inspector** (URL input; automatic seamless reveal of screenshot dropzone + listing text box when a site returns `blocked`).
4. **`/inspections/[id]` (Inspection Detail & Review):**
   - Left: Interactive image canvas with toggleable color-coded bounding boxes + panel switcher + detected languages badge + evidence gallery.
   - Right: Compliance Score gauge, deterministic Status badge, Rule-by-Rule checklist with inline "Verify / Edit" action (enabled for owner Inspector / Admin), Readability & Font metrics, and **Export PDF / Export DOCX** buttons.
5. **`/repository` (Shared Search & History):** Full search bar, multi-filter pills (status, rule, language, "My Scans Only"), bulk **CSV Export**.
6. **`/admin` (Admin Console):** User management (`Inspector`/`Admin` accounts), per-rule penalty weights, and global readability threshold tuning.

---

## 6. Deployment & Documentation Deliverable

- **Project Structure (`C:\Users\Lenovo\Downloads\complilens`):**
  - `backend/` — FastAPI app, OpenCV + OCR adapters, `scripts/download_ocr_packs.py`, Legal Metrology rule engine, exporters, pytest suite, `Dockerfile`.
  - `frontend/` — Next.js App Router + Tailwind CSS responsive UI.
  - `docs/` — `architecture-and-deployment.md` (system architecture, ER diagram, ₹0 local run & Vercel + Hugging Face Spaces + Supabase deployment guide).
- **Local 2-Command Dev Run:** `uvicorn app.main:app --reload` (auto-creates SQLite DB + seeds demo users and sample inspections) and `npm run dev`.

---

## 7. Decisions Left to the Builder

The implementing engineer/agent may decide the following without further approval:
- Exact UI component primitives (e.g., `shadcn/ui` or custom Tailwind components) and charting library (`recharts` or `chart.js`).
- Exact SQLModel/SQLAlchemy layout, JWT library (`PyJWT` / `python-jose`), and password hashing helper (`passlib`/`bcrypt`).
- Exact LRU cache implementation for PaddleOCR language models and automated unit/integration test fixtures.
