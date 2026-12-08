"use client";

import React, { useState } from "react";
import { DeclarationResultItem, InspectionImageItem, mediaUrl } from "@/lib/api";

export function BBoxCanvas({
  image,
  results,
}: {
  image: InspectionImageItem;
  results: DeclarationResultItem[];
}) {
  const [showOverlay, setShowOverlay] = useState(true);
  const [mode, setMode] = useState<"rules" | "ocr">("rules");
  const [hoveredTip, setHoveredTip] = useState<string | null>(null);

  const imgW = image.image_width || 800;
  const imgH = image.image_height || 600;
  const ruleBoxes = results.filter(
    (r) => r.bbox && (r.source_image_id != null ? r.source_image_id === image.id : r.source_panel === image.panel_type)
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs">
          <button
            type="button"
            onClick={() => setShowOverlay((v) => !v)}
            className={`px-2.5 py-1 rounded border font-medium ${
              showOverlay ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-700 border-slate-300"
            }`}
          >
            {showOverlay ? "Overlay: ON" : "Overlay: OFF"}
          </button>
          <button
            type="button"
            onClick={() => setMode("rules")}
            className={`px-2.5 py-1 rounded border font-medium ${
              mode === "rules" ? "bg-emerald-600 text-white border-emerald-600" : "bg-white text-slate-700 border-slate-300"
            }`}
          >
            Rule Boxes ({ruleBoxes.length})
          </button>
          <button
            type="button"
            onClick={() => setMode("ocr")}
            className={`px-2.5 py-1 rounded border font-medium ${
              mode === "ocr" ? "bg-sky-600 text-white border-sky-600" : "bg-white text-slate-700 border-slate-300"
            }`}
          >
            Raw OCR ({image.ocr_boxes.length})
          </button>
        </div>
        <div className="flex flex-wrap gap-1">
          {image.detected_languages.map((lang) => (
            <span key={lang} className="px-2 py-0.5 text-xs bg-indigo-50 text-indigo-700 border border-indigo-200 rounded">
              Script: {lang.toUpperCase()}
            </span>
          ))}
        </div>
      </div>

      <div className="relative w-full overflow-hidden rounded-lg border border-slate-200 bg-slate-950">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={mediaUrl(image.file_url)}
          alt={`Package panel ${image.panel_type}`}
          className="w-full h-auto block select-none"
        />
        {showOverlay && (
          <svg
            viewBox={`0 0 ${imgW} ${imgH}`}
            className="absolute inset-0 w-full h-full"
            preserveAspectRatio="none"
          >
            {mode === "rules"
              ? ruleBoxes.map((r) => {
                  const [x, y, w, h] = r.bbox!;
                  const stroke = r.severity === "pass" ? "#22c55e" : r.severity === "warning" ? "#f59e0b" : "#ef4444";
                  const tip = `${r.rule_code} (${r.severity.toUpperCase()}): ${r.verified_value || r.extracted_value || r.message}`;
                  return (
                    <g key={r.id} className="cursor-pointer" onMouseEnter={() => setHoveredTip(tip)} onMouseLeave={() => setHoveredTip(null)}>
                      <title>{tip}</title>
                      <rect x={x} y={y} width={w} height={h} fill="rgba(255,255,255,0.04)" stroke={stroke} strokeWidth={4} />
                      <rect x={x} y={Math.max(0, y - 22)} width={Math.max(60, r.rule_code.length * 14)} height={22} fill={stroke} />
                      <text x={x + 6} y={Math.max(15, y - 6)} fill="#ffffff" fontSize="14" fontWeight="bold">
                        {r.rule_code}
                      </text>
                    </g>
                  );
                })
              : image.ocr_boxes.map((b, idx) => {
                  const [x, y, w, h] = b.bbox;
                  const tip = `[${b.script.toUpperCase()} • ${(b.confidence * 100).toFixed(0)}%] ${b.text}`;
                  return (
                    <g key={idx} className="cursor-pointer" onMouseEnter={() => setHoveredTip(tip)} onMouseLeave={() => setHoveredTip(null)}>
                      <title>{tip}</title>
                      <rect x={x} y={y} width={w} height={h} fill="rgba(14,165,233,0.12)" stroke="#0ea5e9" strokeWidth={2} />
                    </g>
                  );
                })}
          </svg>
        )}
      </div>
      {hoveredTip && (
        <div className="text-xs bg-slate-900 text-white px-3 py-1.5 rounded border border-slate-700 truncate">
          {hoveredTip}
        </div>
      )}

      <div className="grid grid-cols-3 gap-2 text-xs text-slate-600 bg-slate-50 p-2.5 rounded border border-slate-200">
        <div>
          <span className="font-semibold">Blur Variance:</span> {image.blur_score.toFixed(1)}
        </div>
        <div>
          <span className="font-semibold">Contrast:</span> {image.contrast_score.toFixed(1)}
        </div>
        <div>
          <span className="font-semibold">Resolution:</span> {image.image_width}x{image.image_height}
        </div>
      </div>
    </div>
  );
}
