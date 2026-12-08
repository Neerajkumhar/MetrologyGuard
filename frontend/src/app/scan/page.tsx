"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Camera, Globe, UploadCloud, AlertCircle } from "lucide-react";
import { apiFetch, InspectionDetail } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const CATEGORIES = [
  "Packaged Food (General)",
  "Tea / Coffee / Spices",
  "Beverage / Liquid Food",
  "Health Supplement / Nutraceutical",
  "Imported Food",
  "Cosmetics & Personal Care",
  "Electronics & Appliances",
  "Household & Cleaning",
  "General Non-Food / Other",
];

const LANGUAGES = [
  { value: "auto", label: "Auto-Detect Script (Recommended)" },
  { value: "en", label: "English" },
  { value: "latin", label: "Latin / European (FR, DE, ES, PT)" },
  { value: "hi", label: "Hindi / Devanagari" },
  { value: "arabic", label: "Arabic" },
  { value: "ch", label: "Chinese (CJK)" },
  { value: "cyrillic", label: "Russian / Cyrillic" },
  { value: "jpn", label: "Japanese" },
  { value: "kor", label: "Korean" },
];

export default function ScanPage() {
  const { user, loading } = useAuth();
  const router = useRouter();
  const [tab, setTab] = useState<"image" | "url">("image");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Shared metadata
  const [productName, setProductName] = useState("");
  const [brand, setBrand] = useState("");
  const [category, setCategory] = useState(CATEGORIES[0]);
  const [language, setLanguage] = useState("auto");
  const [widthCm, setWidthCm] = useState("");
  const [heightCm, setHeightCm] = useState("");
  const [notes, setNotes] = useState("");

  // Image mode
  const [pdpFiles, setPdpFiles] = useState<File[]>([]);
  const [backFiles, setBackFiles] = useState<File[]>([]);
  const [evidenceFiles, setEvidenceFiles] = useState<File[]>([]);
  const [cropJson, setCropJson] = useState("");

  // URL mode & blocked fallback
  const [url, setUrl] = useState("");
  const [blockedReason, setBlockedReason] = useState<string | null>(null);
  const [fallbackScreens, setFallbackScreens] = useState<File[]>([]);
  const [pastedText, setPastedText] = useState("");

  if (loading || !user) return null;

  const handleImageScan = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (pdpFiles.length === 0 && backFiles.length === 0) {
      setError("Please upload or capture at least one front/PDP or back package image.");
      return;
    }

    const fd = new FormData();
    const panels: string[] = [];
    for (const f of pdpFiles) {
      fd.append("files", f);
      panels.push("pdp");
    }
    for (const f of backFiles) {
      fd.append("files", f);
      panels.push("back");
    }
    for (const f of evidenceFiles) {
      fd.append("files", f);
      panels.push("evidence");
    }
    fd.append("panel_types", panels.join(","));
    if (productName) fd.append("product_name", productName);
    if (brand) fd.append("brand", brand);
    fd.append("category", category);
    if (widthCm) fd.append("package_width_cm", widthCm);
    if (heightCm) fd.append("package_height_cm", heightCm);
    if (cropJson) fd.append("crop_box", cropJson);
    if (language !== "auto") fd.append("language_override", language);
    if (notes) fd.append("inspector_notes", notes);

    setSubmitting(true);
    try {
      const created = await apiFetch<InspectionDetail>("/api/inspections/scan-images", { method: "POST", body: fd });
      router.push(`/inspections/${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scan failed");
    } finally {
      setSubmitting(false);
    }
  };

  const handleUrlScan = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBlockedReason(null);
    setSubmitting(true);
    try {
      const res = await apiFetch<
        | (InspectionDetail & { fetch_status: "ok" })
        | { fetch_status: "blocked" | "error"; reason: string; url: string }
      >("/api/inspections/scan-url", {
        method: "POST",
        body: JSON.stringify({
          url,
          product_name: productName || undefined,
          brand: brand || undefined,
          category,
          language_override: language !== "auto" ? language : undefined,
        }),
      });
      if ("id" in res && res.fetch_status === "ok") {
        router.push(`/inspections/${res.id}`);
      } else {
        setBlockedReason(res.reason || "Unable to fetch listing automatically. Upload screenshots or paste listing text below.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "URL scan failed");
    } finally {
      setSubmitting(false);
    }
  };

  const handleHybridFallback = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const fd = new FormData();
    for (const f of fallbackScreens) {
      fd.append("files", f);
    }
    fd.append("source_url", url);
    fd.append("pasted_text", pastedText);
    if (productName) fd.append("product_name", productName);
    if (brand) fd.append("brand", brand);
    fd.append("category", category);
    if (language !== "auto") fd.append("language_override", language);
    if (notes) fd.append("inspector_notes", notes);

    setSubmitting(true);
    try {
      const created = await apiFetch<InspectionDetail>("/api/inspections/scan-hybrid", { method: "POST", body: fd });
      router.push(`/inspections/${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Hybrid scan failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">New Compliance Inspection</h1>
        <p className="text-sm text-slate-500">
          Scan physical package images (multi-panel + camera) or inspect an e-commerce product listing URL.
        </p>
      </div>

      <div className="flex gap-2 border-b border-slate-200 pb-2">
        <button
          type="button"
          onClick={() => {
            setTab("image");
            setBlockedReason(null);
            setError(null);
          }}
          className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-semibold ${
            tab === "image" ? "bg-slate-900 text-white" : "bg-white text-slate-700 border border-slate-200"
          }`}
        >
          <Camera className="w-4 h-4" />
          <span>Package Image Scanner</span>
        </button>
        <button
          type="button"
          onClick={() => {
            setTab("url");
            setError(null);
          }}
          className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-semibold ${
            tab === "url" ? "bg-slate-900 text-white" : "bg-white text-slate-700 border border-slate-200"
          }`}
        >
          <Globe className="w-4 h-4" />
          <span>E-Commerce URL Inspector</span>
        </button>
      </div>

      {error && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-sm">{error}</div>}

      <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-5">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-slate-600 uppercase mb-1">Product Name</label>
            <input
              type="text"
              placeholder="e.g., Rajbaan Masala Chai 250g"
              value={productName}
              onChange={(e) => setProductName(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600 uppercase mb-1">Brand</label>
            <input
              type="text"
              placeholder="e.g., Rajbaan"
              value={brand}
              onChange={(e) => setBrand(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600 uppercase mb-1">Category</label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
            >
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-600 uppercase mb-1">OCR Label Language</label>
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
            >
              {LANGUAGES.map((l) => (
                <option key={l.value} value={l.value}>
                  {l.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {tab === "image" ? (
          <form onSubmit={handleImageScan} className="space-y-4 pt-2 border-t border-slate-100">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="border-2 border-dashed border-slate-300 rounded-lg p-4 text-center">
                <UploadCloud className="w-6 h-6 mx-auto text-emerald-600 mb-1" />
                <div className="text-sm font-semibold">Front / PDP Photo</div>
                <p className="text-xs text-slate-500 mb-2">Camera or file upload</p>
                <input
                  type="file"
                  accept="image/*"
                  capture="environment"
                  multiple
                  onChange={(e) => setPdpFiles(Array.from(e.target.files || []))}
                  className="text-xs w-full"
                />
                {pdpFiles.length > 0 && <div className="mt-1 text-xs text-emerald-700">{pdpFiles.length} selected</div>}
              </div>

              <div className="border-2 border-dashed border-slate-300 rounded-lg p-4 text-center">
                <UploadCloud className="w-6 h-6 mx-auto text-sky-600 mb-1" />
                <div className="text-sm font-semibold">Back / Side Panel</div>
                <p className="text-xs text-slate-500 mb-2">Declarations panel</p>
                <input
                  type="file"
                  accept="image/*"
                  capture="environment"
                  multiple
                  onChange={(e) => setBackFiles(Array.from(e.target.files || []))}
                  className="text-xs w-full"
                />
                {backFiles.length > 0 && <div className="mt-1 text-xs text-sky-700">{backFiles.length} selected</div>}
              </div>

              <div className="border-2 border-dashed border-slate-300 rounded-lg p-4 text-center">
                <UploadCloud className="w-6 h-6 mx-auto text-amber-600 mb-1" />
                <div className="text-sm font-semibold">Evidence Photos</div>
                <p className="text-xs text-slate-500 mb-2">Shelf / bill evidence</p>
                <input
                  type="file"
                  accept="image/*"
                  multiple
                  onChange={(e) => setEvidenceFiles(Array.from(e.target.files || []))}
                  className="text-xs w-full"
                />
                {evidenceFiles.length > 0 && <div className="mt-1 text-xs text-amber-700">{evidenceFiles.length} selected</div>}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 bg-slate-50 p-3 rounded-lg border border-slate-200">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">PDP Width (cm, optional)</label>
                <input
                  type="number"
                  step="0.1"
                  placeholder="e.g. 12"
                  value={widthCm}
                  onChange={(e) => setWidthCm(e.target.value)}
                  className="w-full px-3 py-1.5 rounded border border-slate-300 text-sm bg-white"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">PDP Height (cm, optional)</label>
                <input
                  type="number"
                  step="0.1"
                  placeholder="e.g. 15"
                  value={heightCm}
                  onChange={(e) => setHeightCm(e.target.value)}
                  className="w-full px-3 py-1.5 rounded border border-slate-300 text-sm bg-white"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">PDP Crop [x,y,w,h] (optional)</label>
                <input
                  type="text"
                  placeholder="e.g. [100,120,400,500]"
                  value={cropJson}
                  onChange={(e) => setCropJson(e.target.value)}
                  className="w-full px-3 py-1.5 rounded border border-slate-300 text-sm bg-white"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Inspector Notes</label>
              <textarea
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Store location, batch remarks..."
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-sm disabled:opacity-50"
            >
              {submitting ? "Running Multilingual OCR & Rule Validation..." : "Scan & Validate Package"}
            </button>
          </form>
        ) : (
          <div className="space-y-5 pt-2 border-t border-slate-100">
            <form onSubmit={handleUrlScan} className="space-y-3">
              <label className="block text-xs font-semibold text-slate-600 uppercase">Product Listing URL</label>
              <p className="text-xs text-slate-500">
                Fetches all product gallery images (Flipkart/Amazon/storefronts), filters out UI icons/badges, and auto-detects back-of-pack declaration panels.
              </p>
              <div className="flex gap-2">
                <input
                  type="url"
                  required
                  placeholder="https://example.com/product/..."
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  className="flex-1 px-3 py-2 rounded-lg border border-slate-300 text-sm"
                />
                <button
                  type="submit"
                  disabled={submitting}
                  className="px-5 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-sm font-semibold disabled:opacity-50"
                >
                  {submitting ? "Checking..." : "Inspect URL"}
                </button>
              </div>
            </form>

            {blockedReason && (
              <form onSubmit={handleHybridFallback} className="p-4 rounded-xl bg-amber-50 border border-amber-200 space-y-4">
                <div className="flex items-start gap-2 text-amber-900">
                  <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
                  <div>
                    <div className="font-semibold text-sm">Site Blocked Automated Fetch — Fallback Mode Active</div>
                    <p className="text-xs text-amber-800 mt-0.5">{blockedReason}</p>
                  </div>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Upload Product / Label Screenshots
                  </label>
                  <input
                    type="file"
                    accept="image/*"
                    multiple
                    onChange={(e) => setFallbackScreens(Array.from(e.target.files || []))}
                    className="text-xs w-full"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Paste Listing Declarations / Details
                  </label>
                  <textarea
                    rows={4}
                    value={pastedText}
                    onChange={(e) => setPastedText(e.target.value)}
                    placeholder={"Mfd by ...\nNet Quantity: 200 g\nMRP Rs. 150 (Incl. of all taxes)\nPkd: 11/2026\nCustomer Care: 1800-..."}
                    className="w-full px-3 py-2 rounded-lg border border-amber-300 bg-white text-sm"
                  />
                </div>
                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full py-2.5 rounded-lg bg-amber-600 hover:bg-amber-700 text-white font-semibold text-sm disabled:opacity-50"
                >
                  {submitting ? "Processing Fallback Inspection..." : "Run Hybrid Inspection"}
                </button>
              </form>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
