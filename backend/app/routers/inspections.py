from datetime import date, datetime, timezone
import json
from typing import Literal, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.auth import ensure_owner_or_admin, get_current_user
from app.db import get_session
from app.exports.csv_export import generate_csv_export
from app.exports.docx_report import generate_docx_report
from app.exports.pdf_report import generate_pdf_report
from app.models import (
    DeclarationResult,
    FoodComplianceAssessment,
    Inspection,
    InspectionImage,
    RuleConfig,
    SystemSettings,
    User,
)
from app.vision.symbols import detect_dietary_symbol
from app.ocr.engine import get_ocr_manager
from app.ocr.types import OCRBox
from app.rules.evaluator import PanelInput, evaluate_inspection
from app.rules.keywords import (
    CONSUMER_CARE_KW_RE,
    DATE_VALUE_RE,
    MANUFACTURER_KEYWORDS,
    MFG_DATE_KW_RE,
    MRP_KEYWORD_RE,
    NET_QTY_RE,
    PHONE_OR_EMAIL_RE,
    PIN_CODE_RE,
    PRICE_AMOUNT_RE,
    TAX_INCLUSIVE_RE,
    normalize_ocr_text,
    schedule_ii_min_font_mm,
)
from app.rules.scoring import recompute_from_declarations
from app.scraper.url_inspector import inspect_product_url
from app.storage import get_storage
from app.vision.preprocess import draw_annotated_image, preprocess_image

router = APIRouter(prefix="/api/inspections", tags=["inspections"])


class ScanUrlRequest(BaseModel):
    url: str
    product_name: Optional[str] = None
    brand: Optional[str] = None
    category: str = "FMCG / Packaged Food"
    language_override: Optional[str] = None


class DeclarationOverrideItem(BaseModel):
    rule_code: str
    status: Optional[Literal["pass", "warning", "fail"]] = None
    severity: Optional[Literal["pass", "warning", "critical"]] = None
    verified_value: Optional[str] = None


class VerifyInspectionRequest(BaseModel):
    product_name: Optional[str] = None
    brand: Optional[str] = None
    category: Optional[str] = None
    package_width_cm: Optional[float] = Field(default=None, gt=0)
    package_height_cm: Optional[float] = Field(default=None, gt=0)
    inspector_notes: Optional[str] = None
    overrides: list[DeclarationOverrideItem] = []


def _parse_crop_box(raw: Optional[str]) -> tuple[int, int, int, int] | None:
    if not raw:
        return None
    try:
        vals = json.loads(raw)
        if isinstance(vals, list) and len(vals) == 4:
            return tuple(int(v) for v in vals)  # type: ignore[return-value]
    except Exception:
        pass
    return None


def _deserialize_assessment(row: FoodComplianceAssessment | None) -> dict | None:
    if not row:
        return None
    def _loads(raw: str, default):
        try:
            return json.loads(raw) if raw else default
        except Exception:
            return default
    return {
        "regulatory_scope": row.regulatory_scope,
        "food_sub_category": row.food_sub_category,
        "profile": _loads(row.profile_json, []),
        "ingredients": _loads(row.ingredients_json, {}),
        "nutrition": _loads(row.nutrition_json, {}),
        "regulatory_matrix": _loads(row.regulatory_json, []),
        "narratives": _loads(row.narratives_json, {}),
        "vision_symbols": _loads(row.vision_symbols_json, {}),
    }


def _upsert_assessment(session: Session, insp_id: int, assessment: dict) -> None:
    existing = session.exec(
        select(FoodComplianceAssessment).where(FoodComplianceAssessment.inspection_id == insp_id)
    ).first()
    row = existing or FoodComplianceAssessment(inspection_id=insp_id)
    row.regulatory_scope = assessment.get("regulatory_scope", "lmpc_only")
    row.food_sub_category = assessment.get("food_sub_category", "non_food_commodity")
    row.profile_json = json.dumps(assessment.get("profile", []))
    row.ingredients_json = json.dumps(assessment.get("ingredients", {}))
    row.nutrition_json = json.dumps(assessment.get("nutrition", {}))
    row.regulatory_json = json.dumps(assessment.get("regulatory_matrix", []))
    row.narratives_json = json.dumps(assessment.get("narratives", {}))
    row.vision_symbols_json = json.dumps(assessment.get("vision_symbols", {}))
    row.updated_at = datetime.now(timezone.utc)
    session.add(row)


def _serialize_inspection(session: Session, insp: Inspection) -> dict:
    storage = get_storage()
    images = session.exec(select(InspectionImage).where(InspectionImage.inspection_id == insp.id).order_by(InspectionImage.id)).all()
    results = session.exec(select(DeclarationResult).where(DeclarationResult.inspection_id == insp.id).order_by(DeclarationResult.rule_code)).all()
    assess_row = session.exec(select(FoodComplianceAssessment).where(FoodComplianceAssessment.inspection_id == insp.id)).first()
    inspector = session.get(User, insp.inspector_id)

    img_payloads = []
    for img in images:
        try:
            langs = json.loads(img.detected_languages_json or "[]")
        except Exception:
            langs = []
        try:
            raw_boxes = json.loads(img.ocr_raw_json or "[]")
        except Exception:
            raw_boxes = []
        img_payloads.append(
            {
                "id": img.id,
                "panel_type": img.panel_type,
                "file_url": storage.public_url(img.file_path),
                "annotated_url": storage.public_url(img.annotated_path) if img.annotated_path else None,
                "detected_languages": langs,
                "pdp_pixel_height": img.pdp_pixel_height,
                "image_width": img.image_width,
                "image_height": img.image_height,
                "blur_score": img.blur_score,
                "contrast_score": img.contrast_score,
                "ocr_boxes": raw_boxes,
            }
        )

    res_payloads = []
    for r in results:
        try:
            bbox = json.loads(r.bbox_json) if r.bbox_json else None
        except Exception:
            bbox = None
        res_payloads.append(
            {
                "id": r.id,
                "rule_code": r.rule_code,
                "rule_name": r.rule_name,
                "status": r.status,
                "severity": r.severity,
                "extracted_value": r.extracted_value,
                "verified_value": r.verified_value,
                "source_panel": r.source_panel,
                "source_image_id": r.source_image_id,
                "bbox": bbox,
                "estimated_font_mm": r.estimated_font_mm,
                "relative_font_pct": r.relative_font_pct,
                "message": r.message,
                "is_manually_overridden": r.is_manually_overridden,
            }
        )

    return {
        "id": insp.id,
        "reference_code": insp.reference_code,
        "inspector_id": insp.inspector_id,
        "inspector_name": inspector.name if inspector else "System",
        "source_type": insp.source_type,
        "source_url": insp.source_url,
        "fetch_status": insp.fetch_status,
        "product_name": insp.product_name,
        "brand": insp.brand,
        "category": insp.category,
        "package_width_cm": insp.package_width_cm,
        "package_height_cm": insp.package_height_cm,
        "compliance_score": insp.compliance_score,
        "status": insp.status,
        "inspector_notes": insp.inspector_notes,
        "created_at": insp.created_at.isoformat(),
        "updated_at": insp.updated_at.isoformat(),
        "images": img_payloads,
        "results": res_payloads,
        "assessment": _deserialize_assessment(assess_row),
    }


def _score_back_of_pack(ocr_text: str) -> int:
    """Score how strongly an image's OCR text represents back-of-pack Legal Metrology declarations."""
    norm = normalize_ocr_text(ocr_text)
    lower = norm.lower()
    score = 0
    if any(kw in lower for kw in MANUFACTURER_KEYWORDS):
        score += 3
    if PIN_CODE_RE.search(norm):
        score += 2
    if NET_QTY_RE.search(norm):
        score += 3
    if MRP_KEYWORD_RE.search(norm) or PRICE_AMOUNT_RE.search(norm):
        score += 3
    if TAX_INCLUSIVE_RE.search(norm):
        score += 2
    if MFG_DATE_KW_RE.search(norm) or DATE_VALUE_RE.search(norm):
        score += 2
    if CONSUMER_CARE_KW_RE.search(norm) or PHONE_OR_EMAIL_RE.search(norm):
        score += 2
    for cue in ("ingredients", "nutrition", "nutritional", "fssai", "lic. no", "best before", "expiry", "country of origin"):
        if cue in lower:
            score += 1
    return score


def _run_pipeline_and_persist(
    session: Session,
    current_user: User,
    source_type: str,
    image_items: list[tuple[str, str, bytes, bool]],  # (filename, panel_type, bytes, is_web_thumbnail)
    listing_fields: dict[str, str] | None,
    product_name: Optional[str],
    brand: Optional[str],
    category: str,
    source_url: Optional[str] = None,
    fetch_status: Optional[str] = None,
    package_width_cm: Optional[float] = None,
    package_height_cm: Optional[float] = None,
    crop_box: tuple[int, int, int, int] | None = None,
    language_override: Optional[str] = None,
    inspector_notes: Optional[str] = None,
    auto_classify_panels: bool = False,
) -> Inspection:
    storage = get_storage()
    ocr_mgr = get_ocr_manager()
    rule_configs = session.exec(select(RuleConfig)).all()
    settings_row = session.exec(select(SystemSettings)).first() or SystemSettings()

    ref_code = f"CL-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid4().hex[:6].upper()}"
    preprocessed_records: list[tuple[str, str, bytes, bool, object, object]] = []
    panel_inputs: list[PanelInput] = []

    best_symbol: dict | None = None
    for idx, (fname, panel_type, raw_bytes, is_thumb) in enumerate(image_items):
        if panel_type == "evidence":
            try:
                preprocess_image(raw_bytes)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Invalid evidence image '{fname}': {exc}")
            preprocessed_records.append((fname, panel_type, raw_bytes, is_thumb, None, None))
            continue
        try:
            prep = preprocess_image(raw_bytes, crop_box=crop_box if idx == 0 else None)
        except ValueError as exc:
            if auto_classify_panels:
                # Skip corrupt/unsupported remote assets individually instead of failing the URL scan
                continue
            raise HTTPException(status_code=400, detail=f"Invalid image '{fname}': {exc}")

        # Skip tiny UI/icon badges & 1x1 tracking pixels when inspecting scraped galleries
        if auto_classify_panels and (max(prep.width, prep.height) < 200 or min(prep.width, prep.height) < 190):
            continue

        ocr_res = ocr_mgr.extract(prep.enhanced_bgr, language_override=language_override)
        sym_res = detect_dietary_symbol(raw_bytes, ocr_text=ocr_res.full_text)
        if sym_res.status != "not_detected" and (
            best_symbol is None
            or (sym_res.detection_method == "opencv_shape" and best_symbol.get("detection_method") != "opencv_shape")
            or sym_res.confidence > float(best_symbol.get("confidence", 0.0))
        ):
            best_symbol = {
                "status": sym_res.status,
                "confidence": sym_res.confidence,
                "bbox": list(sym_res.bbox) if sym_res.bbox else None,
                "detection_method": sym_res.detection_method,
                "message": sym_res.message,
            }
        thumb_flag = is_thumb or (source_type == "url" and max(prep.width, prep.height) < 500)
        rec_idx = len(preprocessed_records)
        panel_inputs.append(
            PanelInput(
                panel_type=panel_type,
                image_width=prep.width,
                image_height=prep.height,
                pdp_pixel_height=prep.pdp_pixel_height,
                blur_score=prep.blur_score,
                contrast_score=prep.contrast_score,
                ocr_boxes=ocr_res.boxes,
                is_web_thumbnail=thumb_flag,
                image_id=rec_idx,
            )
        )
        preprocessed_records.append((fname, panel_type, raw_bytes, thumb_flag, prep, ocr_res))

    if auto_classify_panels and panel_inputs:
        scored: list[tuple[PanelInput, int]] = []
        for p_in in panel_inputs:
            rec_idx = p_in.image_id or 0
            _fn, _pt, _rb, _tf, _pr, ocr_res = preprocessed_records[rec_idx]
            b_score = _score_back_of_pack(ocr_res.full_text)
            scored.append((p_in, b_score))

        if scored:
            min_score = min(s for _, s in scored)
            has_pdp = False
            for p_in, b_score in scored:
                rec_idx = p_in.image_id or 0
                fname, _pt, raw_bytes, thumb_flag, prep, ocr_res = preprocessed_records[rec_idx]
                # Classify every image strictly as Front ('pdp') or Back ('back')
                if len(scored) > 1 and (b_score >= 2 or (b_score >= 1 and b_score > min_score)):
                    new_type = "back"
                else:
                    new_type = "pdp"
                    has_pdp = True
                p_in.panel_type = new_type
                preprocessed_records[rec_idx] = (fname, new_type, raw_bytes, thumb_flag, prep, ocr_res)

            # Guarantee at least one Front ('pdp') panel when multiple images exist
            if not has_pdp:
                lowest_p_in, _ = min(scored, key=lambda pair: pair[1])
                lowest_p_in.panel_type = "pdp"
                r_idx = lowest_p_in.image_id or 0
                fn, _pt, rb, tf, pr, oc = preprocessed_records[r_idx]
                preprocessed_records[r_idx] = (fn, "pdp", rb, tf, pr, oc)

    summary = evaluate_inspection(
        panels=panel_inputs,
        listing_fields=listing_fields,
        product_name=product_name,
        package_width_cm=package_width_cm,
        package_height_cm=package_height_cm,
        rule_configs=rule_configs,
        settings=settings_row,
        source_type=source_type,
        brand=brand,
        category=category,
        veg_symbol_info=best_symbol,
    )

    insp = Inspection(
        reference_code=ref_code,
        inspector_id=current_user.id,
        source_type=source_type,
        source_url=source_url,
        fetch_status=fetch_status,
        product_name=(product_name or "Scanned Packaged Commodity").strip(),
        brand=brand.strip() if brand else None,
        category=category or "FMCG / Packaged Food",
        package_width_cm=package_width_cm,
        package_height_cm=package_height_cm,
        compliance_score=summary.compliance_score,
        status=summary.overall_status,
        inspector_notes=inspector_notes,
    )
    session.add(insp)
    session.commit()
    session.refresh(insp)

    idx_to_img_id: dict[int, int] = {}
    for idx, (fname, panel_type, raw_bytes, _is_thumb, prep, ocr_res) in enumerate(preprocessed_records):
        safe_name = f"{idx}_{uuid4().hex[:8]}.png"
        orig_key = storage.save_bytes(f"inspections/{insp.id}/{safe_name}", raw_bytes, "image/png")

        if prep is None or ocr_res is None:
            session.add(
                InspectionImage(
                    inspection_id=insp.id,
                    panel_type="evidence",
                    file_path=orig_key,
                )
            )
            continue

        ann_boxes = [
            {
                "bbox": list(r.bbox),
                "label": f"{r.rule_code}",
                "severity": r.severity,
            }
            for r in summary.results
            if r.bbox and r.source_image_id == idx
        ]
        # Fallback: also draw raw OCR boxes if rule boxes didn't map directly to this image
        if not ann_boxes and ocr_res.boxes:
            ann_boxes = [
                {"bbox": list(b.bbox), "label": b.text[:24], "severity": "pass"}
                for b in ocr_res.boxes[:12]
            ]

        ann_bytes = draw_annotated_image(raw_bytes, ann_boxes)
        ann_key = storage.save_bytes(f"inspections/{insp.id}/ann_{safe_name}", ann_bytes, "image/png")
        raw_json = json.dumps(
            [{"text": b.text, "bbox": list(b.bbox), "confidence": b.confidence, "script": b.script} for b in ocr_res.boxes]
        )

        img_row = InspectionImage(
            inspection_id=insp.id,
            panel_type=panel_type,
            file_path=orig_key,
            annotated_path=ann_key,
            detected_languages_json=json.dumps(ocr_res.detected_languages),
            pdp_pixel_height=prep.pdp_pixel_height,
            image_width=prep.width,
            image_height=prep.height,
            blur_score=prep.blur_score,
            contrast_score=prep.contrast_score,
            ocr_raw_json=raw_json,
        )
        session.add(img_row)
        session.flush()
        if img_row.id is not None:
            idx_to_img_id[idx] = img_row.id

    for r in summary.results:
        mapped_img_id = idx_to_img_id.get(r.source_image_id) if r.source_image_id is not None else None
        session.add(
            DeclarationResult(
                inspection_id=insp.id,
                rule_code=r.rule_code,
                rule_name=r.rule_name,
                status=r.status,
                severity=r.severity,
                extracted_value=r.extracted_value,
                source_panel=r.source_panel,
                source_image_id=mapped_img_id,
                bbox_json=json.dumps(list(r.bbox)) if r.bbox else None,
                estimated_font_mm=r.estimated_font_mm,
                relative_font_pct=r.relative_font_pct,
                message=r.message,
            )
        )

    if summary.assessment and insp.id is not None:
        _upsert_assessment(session, insp.id, summary.assessment)

    session.commit()
    session.refresh(insp)
    return insp


@router.post("/scan-images", status_code=status.HTTP_201_CREATED)
async def scan_images(
    files: list[UploadFile] = File(...),
    panel_types: str = Form("pdp"),
    product_name: Optional[str] = Form(None),
    brand: Optional[str] = Form(None),
    category: str = Form("FMCG / Packaged Food"),
    package_width_cm: Optional[float] = Form(None),
    package_height_cm: Optional[float] = Form(None),
    crop_box: Optional[str] = Form(None),
    language_override: Optional[str] = Form(None),
    inspector_notes: Optional[str] = Form(None),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    if not files:
        raise HTTPException(status_code=400, detail="At least one image file is required")

    if (package_width_cm is not None and package_width_cm <= 0) or (package_height_cm is not None and package_height_cm <= 0):
        raise HTTPException(status_code=400, detail="Package dimensions must be positive numbers")

    panels_parsed = [p.strip().lower() for p in panel_types.split(",") if p.strip()]
    items: list[tuple[str, str, bytes, bool]] = []
    for idx, f in enumerate(files):
        raw = await f.read()
        ptype = panels_parsed[idx] if idx < len(panels_parsed) else ("pdp" if idx == 0 else "back")
        if ptype not in {"pdp", "back", "side", "screenshot", "evidence"}:
            ptype = "pdp"
        items.append((f.filename or f"upload_{idx}.png", ptype, raw, False))

    insp = _run_pipeline_and_persist(
        session=session,
        current_user=current_user,
        source_type="image",
        image_items=items,
        listing_fields=None,
        product_name=product_name,
        brand=brand,
        category=category,
        package_width_cm=package_width_cm,
        package_height_cm=package_height_cm,
        crop_box=_parse_crop_box(crop_box),
        language_override=language_override,
        inspector_notes=inspector_notes,
    )
    return _serialize_inspection(session, insp)


@router.post("/scan-url")
def scan_url(
    payload: ScanUrlRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    scraped = inspect_product_url(payload.url)
    if scraped.fetch_status != "ok":
        return {
            "fetch_status": scraped.fetch_status,
            "reason": scraped.reason,
            "url": scraped.url,
        }

    image_items: list[tuple[str, str, bytes, bool]] = []
    for idx, (fname, data) in enumerate(scraped.downloaded_images):
        ptype = "pdp" if idx == 0 else "back"
        image_items.append((fname, ptype, data, False))

    insp = _run_pipeline_and_persist(
        session=session,
        current_user=current_user,
        source_type="url",
        image_items=image_items,
        listing_fields=scraped.listing_fields,
        product_name=payload.product_name or scraped.product_name,
        brand=payload.brand or scraped.brand,
        category=payload.category,
        source_url=scraped.url,
        fetch_status="ok",
        language_override=payload.language_override,
        auto_classify_panels=True,
    )

    data = _serialize_inspection(session, insp)
    data["fetch_status"] = "ok"
    return data


@router.post("/scan-hybrid", status_code=status.HTTP_201_CREATED)
async def scan_hybrid(
    files: list[UploadFile] = File(default=[]),
    source_url: str = Form(""),
    pasted_text: str = Form(""),
    product_name: Optional[str] = Form(None),
    brand: Optional[str] = Form(None),
    category: str = Form("FMCG / Packaged Food"),
    language_override: Optional[str] = Form(None),
    inspector_notes: Optional[str] = Form(None),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    if not files and not pasted_text.strip():
        raise HTTPException(status_code=400, detail="Provide at least one screenshot or pasted listing text")

    items: list[tuple[str, str, bytes, bool]] = []
    for idx, f in enumerate(files):
        raw = await f.read()
        if raw:
            items.append((f.filename or f"screen_{idx}.png", "pdp" if idx == 0 else "screenshot", raw, False))

    if not items and not pasted_text.strip():
        raise HTTPException(status_code=400, detail="Provide at least one non-empty screenshot or pasted listing text")

    listing_fields: dict[str, str] = {}
    for idx, line in enumerate(pasted_text.splitlines()):
        clean = line.strip()
        if not clean:
            continue
        if MRP_KEYWORD_RE.search(clean) and PRICE_AMOUNT_RE.search(clean) and "mrp" not in listing_fields:
            listing_fields["mrp"] = clean
        else:
            listing_fields[f"line_{idx + 1}"] = clean

    insp = _run_pipeline_and_persist(
        session=session,
        current_user=current_user,
        source_type="hybrid",
        image_items=items,
        listing_fields=listing_fields or None,
        product_name=product_name,
        brand=brand,
        category=category,
        source_url=source_url or None,
        fetch_status="blocked",
        language_override=language_override,
        inspector_notes=inspector_notes,
        auto_classify_panels=True,
    )
    return _serialize_inspection(session, insp)


@router.post("/{inspection_id}/evidence")
async def attach_evidence(
    inspection_id: int,
    files: list[UploadFile] = File(...),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    insp = session.get(Inspection, inspection_id)
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found")
    ensure_owner_or_admin(current_user, insp.inspector_id)

    storage = get_storage()
    for idx, f in enumerate(files):
        raw = await f.read()
        try:
            preprocess_image(raw)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid evidence image: {exc}")
        key = storage.save_bytes(f"inspections/{insp.id}/ev_{idx}_{uuid4().hex[:8]}.png", raw, "image/png")
        session.add(InspectionImage(inspection_id=insp.id, panel_type="evidence", file_path=key))

    insp.updated_at = datetime.now(timezone.utc)
    session.add(insp)
    session.commit()
    return _serialize_inspection(session, insp)


@router.patch("/{inspection_id}/verify")
def verify_inspection(
    inspection_id: int,
    payload: VerifyInspectionRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    insp = session.get(Inspection, inspection_id)
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found")
    ensure_owner_or_admin(current_user, insp.inspector_id)

    if payload.product_name is not None:
        insp.product_name = payload.product_name.strip()
    if payload.brand is not None:
        insp.brand = payload.brand.strip()
    if payload.category is not None:
        insp.category = payload.category.strip()
    if payload.package_width_cm is not None:
        insp.package_width_cm = payload.package_width_cm
    if payload.package_height_cm is not None:
        insp.package_height_cm = payload.package_height_cm
    if payload.inspector_notes is not None:
        insp.inspector_notes = payload.inspector_notes

    results = session.exec(select(DeclarationResult).where(DeclarationResult.inspection_id == insp.id)).all()
    res_map = {r.rule_code: r for r in results}

    for ov in payload.overrides:
        row = res_map.get(ov.rule_code)
        if not row:
            continue
        if ov.status is not None:
            row.status = ov.status
        if ov.severity is not None:
            row.severity = ov.severity
        if ov.verified_value is not None:
            row.verified_value = ov.verified_value
        row.is_manually_overridden = True
        session.add(row)

    images = session.exec(select(InspectionImage).where(InspectionImage.inspection_id == insp.id)).all()
    non_ev_images = [img for img in images if img.panel_type != "evidence"]
    rule_configs = session.exec(select(RuleConfig)).all()
    settings_row = session.exec(select(SystemSettings)).first() or SystemSettings()

    # Re-evaluate calibrated mm height for R-07 if dimensions were entered and R-07 wasn't manually overridden
    r07 = res_map.get("R-07")
    if (
        r07
        and not any(o.rule_code == "R-07" for o in payload.overrides)
        and insp.package_width_cm
        and insp.package_height_cm
        and r07.relative_font_pct
    ):
        mm_est = round((r07.relative_font_pct / 100.0) * (insp.package_height_cm * 10.0), 2)
        req_mm = schedule_ii_min_font_mm(insp.package_width_cm * insp.package_height_cm)
        r07.estimated_font_mm = mm_est
        blur_low = any(img.blur_score < settings_row.min_blur_variance for img in non_ev_images)
        contrast_low = any(img.contrast_score < settings_row.min_contrast_score for img in non_ev_images)
        if mm_est < req_mm:
            r07.status = "fail"
            r07.severity = "critical"
            r07.message = f"Calibrated height ({mm_est} mm) is below Schedule II minimum ({req_mm} mm)."
        elif blur_low or contrast_low:
            r07.status = "warning"
            r07.severity = "warning"
            r07.message = "Font height meets Schedule II, but image blur or contrast is below threshold."
        else:
            r07.status = "pass"
            r07.severity = "pass"
            r07.message = f"Calibrated height ({mm_est} mm >= {req_mm} mm) passes."
        session.add(r07)

    confs = []
    for img in non_ev_images:
        try:
            for item in json.loads(img.ocr_raw_json or "[]"):
                confs.append(float(item.get("confidence", 0.0)))
        except Exception:
            pass
    if confs:
        avg_conf = sum(confs) / len(confs)
    elif non_ev_images:
        avg_conf = 0.0
    else:
        avg_conf = 0.90

    score, overall_status = recompute_from_declarations(results, rule_configs, avg_conf, settings_row)

    # Recompute FoodComplianceAssessment when metadata (category/product/brand) or overrides change
    meta_changed = any(v is not None for v in (payload.category, payload.product_name, payload.brand))
    assess_row = session.exec(select(FoodComplianceAssessment).where(FoodComplianceAssessment.inspection_id == insp.id)).first()
    if meta_changed or payload.overrides or assess_row is None:
        reconstructed_panels: list[PanelInput] = []
        for img in non_ev_images:
            raw_boxes = []
            try:
                for b in json.loads(img.ocr_raw_json or "[]"):
                    raw_boxes.append(
                        OCRBox(
                            text=str(b.get("text", "")),
                            bbox=tuple(int(x) for x in b.get("bbox", [0, 0, 1, 1])),
                            confidence=float(b.get("confidence", 0.0)),
                            script=str(b.get("script", "en")),
                        )
                    )
            except Exception:
                pass
            reconstructed_panels.append(
                PanelInput(
                    panel_type=img.panel_type,
                    image_width=img.image_width,
                    image_height=img.image_height,
                    pdp_pixel_height=img.pdp_pixel_height,
                    blur_score=img.blur_score,
                    contrast_score=img.contrast_score,
                    ocr_boxes=raw_boxes,
                    image_id=img.id,
                )
            )
        prior_sym = None
        if assess_row and assess_row.vision_symbols_json:
            try:
                prior_sym = json.loads(assess_row.vision_symbols_json)
            except Exception:
                prior_sym = None
        verified_fields = {r.rule_name: r.verified_value for r in results if r.verified_value}
        re_summary = evaluate_inspection(
            panels=reconstructed_panels,
            listing_fields=verified_fields or None,
            product_name=insp.product_name,
            package_width_cm=insp.package_width_cm,
            package_height_cm=insp.package_height_cm,
            rule_configs=rule_configs,
            settings=settings_row,
            source_type=insp.source_type,
            brand=insp.brand,
            category=insp.category,
            veg_symbol_info=prior_sym,
        )
        if re_summary.assessment and insp.id is not None:
            re_summary.assessment["narratives"]["executive_summary"] = (
                f"{insp.product_name} audited under scope '{re_summary.assessment['regulatory_scope']}' — "
                f"Score: {score}/100 ({overall_status.upper()})."
            )
            _upsert_assessment(session, insp.id, re_summary.assessment)

    insp.compliance_score = score
    insp.status = overall_status
    insp.updated_at = datetime.now(timezone.utc)
    session.add(insp)
    session.commit()
    return _serialize_inspection(session, insp)


def _filter_inspections(
    session: Session,
    current_user: User,
    q: Optional[str] = None,
    status_filter: Optional[str] = None,
    source_type: Optional[str] = None,
    rule_code: Optional[str] = None,
    language: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    mine_only: bool = False,
) -> list[Inspection]:
    stmt = select(Inspection).order_by(Inspection.created_at.desc())
    if mine_only:
        stmt = stmt.where(Inspection.inspector_id == current_user.id)
    if status_filter:
        stmt = stmt.where(Inspection.status == status_filter)
    if source_type:
        stmt = stmt.where(Inspection.source_type == source_type)

    rows = session.exec(stmt).all()
    filtered: list[Inspection] = []
    q_lower = q.strip().lower() if q else None

    for insp in rows:
        insp_date = insp.created_at.date()
        if date_from and insp_date < date_from:
            continue
        if date_to and insp_date > date_to:
            continue
        if q_lower:
            hay = f"{insp.reference_code} {insp.product_name} {insp.brand or ''} {insp.category}".lower()
            if q_lower not in hay:
                continue
        if rule_code:
            has_fail = session.exec(
                select(DeclarationResult).where(
                    DeclarationResult.inspection_id == insp.id,
                    DeclarationResult.rule_code == rule_code,
                    DeclarationResult.severity != "pass",
                )
            ).first()
            if not has_fail:
                continue
        if language:
            imgs = session.exec(select(InspectionImage).where(InspectionImage.inspection_id == insp.id)).all()
            langs_str = " ".join(img.detected_languages_json for img in imgs).lower()
            if language.lower() not in langs_str:
                continue
        filtered.append(insp)
    return filtered


@router.get("/export/csv")
def export_csv(
    q: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    source_type: Optional[str] = Query(None),
    rule_code: Optional[str] = Query(None),
    language: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    mine_only: bool = Query(False),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    rows = _filter_inspections(
        session, current_user, q, status_filter, source_type, rule_code, language, date_from, date_to, mine_only
    )
    bundle = []
    for insp in rows:
        res = session.exec(select(DeclarationResult).where(DeclarationResult.inspection_id == insp.id)).all()
        user = session.get(User, insp.inspector_id)
        bundle.append((insp, res, user))

    csv_bytes = generate_csv_export(bundle)
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="complilens-inspections.csv"'},
    )


@router.get("")
def list_inspections(
    q: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    source_type: Optional[str] = Query(None),
    rule_code: Optional[str] = Query(None),
    language: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    mine_only: bool = Query(False),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    matched = _filter_inspections(
        session, current_user, q, status_filter, source_type, rule_code, language, date_from, date_to, mine_only
    )
    total = len(matched)
    start = (page - 1) * limit
    page_rows = matched[start : start + limit]
    items = []
    for insp in page_rows:
        user = session.get(User, insp.inspector_id)
        items.append(
            {
                "id": insp.id,
                "reference_code": insp.reference_code,
                "inspector_id": insp.inspector_id,
                "inspector_name": user.name if user else "System",
                "source_type": insp.source_type,
                "product_name": insp.product_name,
                "brand": insp.brand,
                "category": insp.category,
                "compliance_score": insp.compliance_score,
                "status": insp.status,
                "created_at": insp.created_at.isoformat(),
            }
        )
    return {"total": total, "page": page, "limit": limit, "items": items}


@router.get("/{inspection_id}")
def get_inspection_detail(
    inspection_id: int,
    _: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    insp = session.get(Inspection, inspection_id)
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found")
    return _serialize_inspection(session, insp)


@router.get("/{inspection_id}/export")
def export_single_inspection(
    inspection_id: int,
    format: str = Query("pdf"),
    _: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    insp = session.get(Inspection, inspection_id)
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found")

    images = session.exec(select(InspectionImage).where(InspectionImage.inspection_id == insp.id).order_by(InspectionImage.id)).all()
    results = session.exec(select(DeclarationResult).where(DeclarationResult.inspection_id == insp.id).order_by(DeclarationResult.rule_code)).all()
    assess_row = session.exec(select(FoodComplianceAssessment).where(FoodComplianceAssessment.inspection_id == insp.id)).first()
    assessment = _deserialize_assessment(assess_row)
    inspector = session.get(User, insp.inspector_id)
    storage = get_storage()

    fmt = format.lower().strip()
    if fmt == "pdf":
        data = generate_pdf_report(insp, images, results, inspector, storage, assessment=assessment)
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{insp.reference_code}.pdf"'},
        )
    if fmt == "docx":
        data = generate_docx_report(insp, images, results, inspector, storage, assessment=assessment)
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{insp.reference_code}.docx"'},
        )
    raise HTTPException(status_code=400, detail="Unsupported export format; use 'pdf' or 'docx'")
