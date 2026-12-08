"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Search, Download } from "lucide-react";
import { apiFetch, downloadFile, InspectionListItem } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { StatusBadge } from "@/components/StatusBadge";

export default function RepositoryPage() {
  const { user, loading } = useAuth();
  const [items, setItems] = useState<InspectionListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [sourceType, setSourceType] = useState("");
  const [ruleCode, setRuleCode] = useState("");
  const [language, setLanguage] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [mineOnly, setMineOnly] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const buildQuery = () => {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (status) params.set("status", status);
    if (sourceType) params.set("source_type", sourceType);
    if (ruleCode) params.set("rule_code", ruleCode);
    if (language) params.set("language", language);
    if (dateFrom) params.set("date_from", dateFrom);
    if (dateTo) params.set("date_to", dateTo);
    if (mineOnly) params.set("mine_only", "true");
    return params.toString();
  };

  useEffect(() => {
    if (!user) return;
    const qs = buildQuery();
    setError(null);
    apiFetch<{ total: number; items: InspectionListItem[] }>(`/api/inspections?${qs}`)
      .then((res) => {
        setItems(res.items);
        setTotal(res.total);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load repository"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user, q, status, sourceType, ruleCode, language, dateFrom, dateTo, mineOnly]);

  if (loading || !user) return null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Inspection Repository</h1>
          <p className="text-sm text-slate-500">Searchable history of scanned packaged commodities and violation records ({total})</p>
        </div>
        <button
          type="button"
          onClick={() => downloadFile(`/api/inspections/export/csv?${buildQuery()}`, "complilens-inspections.csv").catch((e) => setError(e.message))}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold"
        >
          <Download className="w-4 h-4" />
          <span>Export CSV</span>
        </button>
      </div>

      {error && <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-sm">{error}</div>}

      <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-3">
        <div className="relative lg:col-span-2">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder="Search product, brand, reference ID..."
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="w-full pl-9 pr-3 py-2 rounded-lg border border-slate-300 text-sm"
          />
        </div>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white">
          <option value="">All Statuses</option>
          <option value="compliant">Compliant</option>
          <option value="needs_review">Needs Review</option>
          <option value="non_compliant">Non-Compliant</option>
        </select>
        <select value={sourceType} onChange={(e) => setSourceType(e.target.value)} className="px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white">
          <option value="">All Sources</option>
          <option value="image">Package Image</option>
          <option value="url">E-Commerce URL</option>
          <option value="hybrid">Hybrid Fallback</option>
        </select>
        <select value={language} onChange={(e) => setLanguage(e.target.value)} className="px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white">
          <option value="">All Scripts</option>
          <option value="en">English</option>
          <option value="latin">Latin / EU</option>
          <option value="hi">Hindi</option>
          <option value="arabic">Arabic</option>
          <option value="ch">Chinese</option>
        </select>
        <div className="flex items-center gap-1">
          <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="w-full px-2 py-2 rounded-lg border border-slate-300 text-xs bg-white" title="From Date" />
          <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="w-full px-2 py-2 rounded-lg border border-slate-300 text-xs bg-white" title="To Date" />
        </div>
        <div className="flex items-center justify-between gap-2">
          <select value={ruleCode} onChange={(e) => setRuleCode(e.target.value)} className="flex-1 px-2 py-2 rounded-lg border border-slate-300 text-sm bg-white">
            <option value="">Any Rule</option>
            {["R-01", "R-02", "R-03", "R-04", "R-05", "R-06", "R-07", "R-08"].map((c) => (
              <option key={c} value={c}>
                Violated {c}
              </option>
            ))}
          </select>
          <label className="flex items-center gap-1.5 text-xs text-slate-700 whitespace-nowrap">
            <input type="checkbox" checked={mineOnly} onChange={(e) => setMineOnly(e.target.checked)} />
            <span>Mine</span>
          </label>
        </div>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-600">
            <tr>
              <th className="px-4 py-3">Ref ID</th>
              <th className="px-4 py-3">Product</th>
              <th className="px-4 py-3">Source</th>
              <th className="px-4 py-3">Inspector</th>
              <th className="px-4 py-3">Score</th>
              <th className="px-4 py-3">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {items.map((row) => (
              <tr key={row.id} className="hover:bg-slate-50">
                <td className="px-4 py-3 font-mono text-xs">
                  <Link href={`/inspections/${row.id}`} className="text-emerald-700 hover:underline font-semibold">
                    {row.reference_code}
                  </Link>
                </td>
                <td className="px-4 py-3">
                  <div className="font-medium text-slate-900">{row.product_name}</div>
                  <div className="text-xs text-slate-500">
                    {row.brand || "-"} • {row.category}
                  </div>
                </td>
                <td className="px-4 py-3 text-xs uppercase text-slate-600">{row.source_type}</td>
                <td className="px-4 py-3 text-xs text-slate-600">{row.inspector_name}</td>
                <td className="px-4 py-3 font-semibold">{row.compliance_score}</td>
                <td className="px-4 py-3">
                  <StatusBadge status={row.status} />
                </td>
              </tr>
            ))}
            {items.length === 0 && (
              <tr>
                <td colSpan={6} className="px-4 py-10 text-center text-slate-500">
                  No matching inspections found.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
