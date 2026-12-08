# CompliLens — SIH26034 Legal Metrology Compliance Platform

Automated compliance checking platform for **Legal Metrology (Packaged Commodities) Rules, 2011** built on a 100% free open-source stack (`Next.js` + `FastAPI` + `OpenCV` + `Multilingual Auto-Detect OCR` + `ReportLab/python-docx`).

## Key Capabilities
- **Dual-Mode Inspection:** Multi-panel package photo / mobile camera scanning (`PDP`, `Back`, `Side`, `Evidence`) + E-Commerce URL metadata & image checking with seamless screenshot/text fallback when blocked.
- **Multilingual Auto-Detect OCR (Offline-Ready):** Script detection + pre-downloaded local packs (`en`, `latin`, `hi`, `arabic`, `ch`, `cyrillic`, `jpn`, `kor`) via `backend/scripts/download_ocr_packs.py`.
- **2011 Rules Engine (`R-01`..`R-08`):** Validates Manufacturer/Packer/Importer, Generic Name, Net Quantity (SI units), MRP (tax-inclusive & price mismatch), Mfg/Pkd Date (distinct from expiry-only), Consumer Care, Font Size & Readability (`Schedule II` mm calibration + blur/contrast), and PDP Placement.
- **Reports & RBAC:** Interactive bounding-box viewer, manual verification/calibration, shared repository search, Admin threshold tuning, and **PDF / DOCX / CSV** exports.

See [docs/architecture-and-deployment.md](docs/architecture-and-deployment.md) for architecture and ₹0 setup/deployment steps.
