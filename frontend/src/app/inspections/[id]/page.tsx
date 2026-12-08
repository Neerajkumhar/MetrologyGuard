"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { FileText, FileSpreadsheet, Upload, Check, X } from "lucide-react";
import { apiFetch, DeclarationResultItem, downloadFile, InspectionDetail, mediaUrl } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { BBoxCanvas } from "@/components/BBoxCanvas";
import { FoodAuditTabs } from "@/components/FoodAuditTabs";
import { StatusBadge } from "@/components/StatusBadge";

export default function InspectionDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { user, loading } = useAuth();
  const [data, setData] = useState<InspectionDetail | null>(null);
  const [activeTab, setActiveTab] = useState<"checklist" | "profile" | "ingredients" | "nutrition" | "regulatory">("checklist");
  const [activeImgIdx, setActiveImgIdx] = useState(0);
  const [editingRule, setEditingRule] = useState<DeclarationResultItem | null>(null);
  const [overrideVal, setOverrideVal] = useState("");
  const [overrideStatus, setOverrideStatus] = useState("pass");
  const [overrideSeverity, setOverrideSeverity] = useState("pass");
  const [widthCm, setWidthCm] = useState("");
  const [heightCm, setHeightCm] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const loadDetail = useCallback(() => {
    apiFetch<InspectionDetail>(`/api/inspections/${id}`)
      .then((d) => {
        setData(d);
        setWidthCm(d.package_width_cm ? String(d.package_width_cm) : "");
        setHeightCm(d.package_height_cm ? String(d.package_height_cm) : "");
        setNotes(d.inspector_notes || "");
      })
      .catch((e) => setError(e.message));
  }, [id]);

  useEffect(() => {
    if (user) loadDetail();
  }, [user, loadDetail]);

  if (loading || !user) return null;
  if (!data) return <div className="p-8 text-center text-slate-500">{error || "Loading inspection..."}</div>;

  const canEdit = user.role === "admin" || user.id === data.inspector_id;
  const labelImages = data.images.filter((i) => i.panel_type !== "evidence");
  const evidenceImages = data.images.filter((i) => i.panel_type === "evidence");
  const activeImg = labelImages[activeImgIdx] || null;

  const handleSaveCalibration = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const updated = await apiFetch<InspectionDetail>(`/api/inspections/${id}/verify`, {
        method: "PATCH",
        body: JSON.stringify({
          package_width_cm: widthCm ? Number(widthCm) : undefined,
          package_height_cm: heightCm ? Number(heightCm) : undefined,
          inspector_notes: notes,
        }),
      });
      setData(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    } finally {
      setSaving(false);
    }
  };

  const handleRuleOverride = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingRule) return;
    setSaving(true);
    try {
      const updated = await apiFetch<InspectionDetail>(`/api/inspections/${id}/verify`, {
        method: "PATCH",
        body: JSON.stringify({
          overrides: [
            {
              rule_code: editingRule.rule_code,
              status: overrideStatus,
              severity: overrideSeverity,
              verified_value: overrideVal,
            },
          ],
        }),
      });
      setData(updated);
      setEditingRule(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Override failed");
    } finally {
      setSaving(false);
    }
  };

  const handleEvidenceUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("files", f));
    setSaving(true);
    try {
      const updated = await apiFetch<InspectionDetail>(`/api/inspections/${id}/evidence`, {
        method: "POST",
        body: fd,
      });
      setData(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Evidence upload failed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-xl font-bold text-slate-900">{data.product_name}</h1>
            <StatusBadge status={data.status} />
          </div>
          <p className="text-xs text-slate-500 mt-1">
            {data.reference_code} • {data.category} • Inspector: {data.inspector_name} • Score:{" "}
            <strong className="text-slate-900">{data.compliance_score}/100</strong>
          </p>
          {data.source_url && (
            <p className="text-xs text-sky-700 mt-0.5 truncate max-w-xl">Source: {data.source_url}</p>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => downloadFile(`/api/inspections/${id}/export?format=pdf`, `${data.reference_code}.pdf`).catch((e) => setError(e.message))}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold"
          >
            <FileText className="w-4 h-4" />
            <span>Export PDF</span>
          </button>
          <button
            type="button"
            onClick={() => downloadFile(`/api/inspections/${id}/export?format=docx`, `${data.reference_code}.docx`).catch((e) => setError(e.message))}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold"
          >
            <FileSpreadsheet className="w-4 h-4" />
            <span>Export DOCX</span>
          </button>
        </div>
      </div>

      {error && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-sm">{error}</div>}

      {data.assessment && (
        <div className="bg-white rounded-xl border border-slate-200 px-4 py-2.5 shadow-sm flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                ["checklist", `Checklist (${data.results.length} Rules)`],
                ["profile", "20-Field Profile"],
                ["ingredients", "Ingredients & Additives"],
                ["nutrition", "Nutrition & Claims"],
                ["regulatory", "Regulatory Matrix"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setActiveTab(key)}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                  activeTab === key ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2 text-xs">
            <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-medium">
              Scope: {data.assessment.regulatory_scope} ({data.assessment.food_sub_category.replace(/_/g, " ")})
            </span>
            {data.assessment.vision_symbols?.status && data.assessment.vision_symbols.status !== "not_detected" && (
              <span
                className={`px-2 py-0.5 rounded font-semibold ${
                  data.assessment.vision_symbols.status === "veg"
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-amber-100 text-amber-800"
                }`}
              >
                {data.assessment.vision_symbols.status === "veg" ? "VEG EMBLEM" : "NON-VEG EMBLEM"}
              </span>
            )}
          </div>
        </div>
      )}

      {data.assessment && activeTab !== "checklist" ? (
        <FoodAuditTabs activeTab={activeTab} assessment={data.assessment} />
      ) : (
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left: Interactive BBox Canvas & Evidence */}
        <div className="space-y-4">
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Label Scanner & Annotated Overlay</h2>
              {labelImages.length > 1 && (
                <div className="flex gap-1">
                  {labelImages.map((img, i) => (
                    <button
                      key={img.id}
                      type="button"
                      onClick={() => setActiveImgIdx(i)}
                      className={`px-2 py-1 text-xs rounded border ${
                        i === activeImgIdx ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-600"
                      }`}
                    >
                      {img.panel_type === "pdp" ? "FRONT" : img.panel_type.toUpperCase()} #{i + 1}
                    </button>
                  ))}
                </div>
              )}
            </div>
            {activeImg ? (
              <BBoxCanvas image={activeImg} results={data.results} />
            ) : (
              <p className="text-sm text-slate-500 py-8 text-center">No label images attached to this inspection.</p>
            )}
          </div>

          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Supporting Evidence ({evidenceImages.length})</h2>
              {canEdit && (
                <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-xs font-medium cursor-pointer">
                  <Upload className="w-3.5 h-3.5" />
                  <span>Attach Evidence</span>
                  <input
                    type="file"
                    accept="image/*"
                    multiple
                    className="hidden"
                    onChange={(e) => handleEvidenceUpload(e.target.files)}
                  />
                </label>
              )}
            </div>
            {evidenceImages.length === 0 ? (
              <p className="text-xs text-slate-500">No additional evidence photos attached.</p>
            ) : (
              <div className="grid grid-cols-3 gap-2">
                {evidenceImages.map((ev) => (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    key={ev.id}
                    src={mediaUrl(ev.file_url)}
                    alt="Evidence"
                    className="w-full h-24 object-cover rounded border border-slate-200"
                  />
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right: Rule Checklist & Calibration */}
        <div className="space-y-4">
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
            <h2 className="text-sm font-semibold text-slate-900">Compliance Rules Checklist ({data.results.length})</h2>
            <div className="divide-y divide-slate-100">
              {data.results.map((r) => (
                <div key={r.id} className="py-3 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-semibold text-sm text-slate-900">
                      {r.rule_code}: {r.rule_name}
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={r.severity === "critical" ? "fail" : r.severity} />
                      {canEdit && (
                        <button
                          type="button"
                          onClick={() => {
                            setEditingRule(r);
                            setOverrideVal(r.verified_value || r.extracted_value || "");
                            setOverrideStatus(r.status);
                            setOverrideSeverity(r.severity);
                          }}
                          className="text-xs text-sky-600 hover:underline font-medium"
                        >
                          Verify / Edit
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="text-xs text-slate-700 bg-slate-50 px-2.5 py-1.5 rounded border border-slate-100">
                    <span className="font-medium">Value:</span> {r.verified_value || r.extracted_value || "Not detected"}
                    {r.is_manually_overridden && (
                      <span className="ml-2 text-indigo-600 font-semibold">(Manually Verified)</span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500">{r.message}</p>
                </div>
              ))}
            </div>
          </div>

          {canEdit && (
            <form onSubmit={handleSaveCalibration} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
              <h2 className="text-sm font-semibold text-slate-900">Package Dimension Calibration & Remarks</h2>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs text-slate-600 mb-1">PDP Width (cm)</label>
                  <input
                    type="number"
                    step="0.1"
                    min="0.1"
                    value={widthCm}
                    onChange={(e) => setWidthCm(e.target.value)}
                    className="w-full px-3 py-1.5 rounded border border-slate-300 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-600 mb-1">PDP Height (cm)</label>
                  <input
                    type="number"
                    step="0.1"
                    min="0.1"
                    value={heightCm}
                    onChange={(e) => setHeightCm(e.target.value)}
                    className="w-full px-3 py-1.5 rounded border border-slate-300 text-sm"
                  />
                </div>
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Inspector Notes</label>
                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  className="w-full px-3 py-1.5 rounded border border-slate-300 text-sm"
                />
              </div>
              <button
                type="submit"
                disabled={saving}
                className="px-4 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold"
              >
                {saving ? "Recalculating..." : "Update Calibration & Recompute Score"}
              </button>
            </form>
          )}
        </div>
      </div>
      )}

      {editingRule && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <form onSubmit={handleRuleOverride} className="bg-white rounded-xl max-w-md w-full p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">
                Verify {editingRule.rule_code}: {editingRule.rule_name}
              </h3>
              <button type="button" onClick={() => setEditingRule(null)}>
                <X className="w-4 h-4 text-slate-500" />
              </button>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Verified Declaration Text</label>
              <textarea
                rows={2}
                value={overrideVal}
                onChange={(e) => setOverrideVal(e.target.value)}
                className="w-full px-3 py-2 rounded border border-slate-300 text-sm"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Status</label>
                <select
                  value={overrideStatus}
                  onChange={(e) => {
                    const st = e.target.value;
                    setOverrideStatus(st);
                    setOverrideSeverity(st === "pass" ? "pass" : st === "warning" ? "warning" : "critical");
                  }}
                  className="w-full px-3 py-2 rounded border border-slate-300 text-sm bg-white"
                >
                  <option value="pass">PASS</option>
                  <option value="warning">WARNING</option>
                  <option value="fail">FAIL</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Severity</label>
                <select
                  value={overrideSeverity}
                  onChange={(e) => {
                    const sev = e.target.value;
                    setOverrideSeverity(sev);
                    setOverrideStatus(sev === "pass" ? "pass" : sev === "warning" ? "warning" : "fail");
                  }}
                  className="w-full px-3 py-2 rounded border border-slate-300 text-sm bg-white"
                >
                  <option value="pass">PASS</option>
                  <option value="warning">WARNING</option>
                  <option value="critical">CRITICAL</option>
                </select>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setEditingRule(null)}
                className="px-3 py-2 rounded-lg border border-slate-300 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1 px-4 py-2 rounded-lg bg-emerald-600 text-white text-xs font-semibold"
              >
                <Check className="w-3.5 h-3.5" />
                <span>Save Verification</span>
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
