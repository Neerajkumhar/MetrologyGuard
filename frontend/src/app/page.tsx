"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import { PlusCircle, AlertTriangle, CheckCircle2, Clock, FileSearch } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { StatusBadge } from "@/components/StatusBadge";

interface DashboardStats {
  total_inspections: number;
  compliant_count: number;
  needs_review_count: number;
  non_compliant_count: number;
  compliance_rate_pct: number;
  violation_breakdown: { rule_code: string; rule_name: string; violations: number }[];
  recent_inspections: {
    id: number;
    reference_code: string;
    product_name: string;
    source_type: string;
    compliance_score: number;
    status: string;
    created_at: string;
  }[];
}

export default function DashboardPage() {
  const { user, loading } = useAuth();
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [mineOnly, setMineOnly] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    apiFetch<DashboardStats>(`/api/dashboard/stats?mine_only=${mineOnly}`)
      .then(setStats)
      .catch((e) => setError(e.message));
  }, [user, mineOnly]);

  if (loading || !user) return <div className="p-8 text-center text-slate-500">Loading enforcement workspace...</div>;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Enforcement Dashboard</h1>
          <p className="text-sm text-slate-500">Real-time packaged commodity compliance & Legal Metrology monitoring</p>
        </div>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-sm text-slate-700 bg-white px-3 py-2 rounded-lg border border-slate-200 cursor-pointer">
            <input type="checkbox" checked={mineOnly} onChange={(e) => setMineOnly(e.target.checked)} />
            <span>My Scans Only</span>
          </label>
          <Link
            href="/scan"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold"
          >
            <PlusCircle className="w-4 h-4" />
            <span>New Inspection</span>
          </Link>
        </div>
      </div>

      {error && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 rounded-lg text-sm">{error}</div>}

      {stats && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
              <div className="flex items-center justify-between text-slate-500 text-xs font-medium">
                <span>TOTAL INSPECTIONS</span>
                <FileSearch className="w-4 h-4 text-slate-400" />
              </div>
              <div className="mt-2 text-3xl font-bold">{stats.total_inspections}</div>
            </div>
            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
              <div className="flex items-center justify-between text-emerald-600 text-xs font-medium">
                <span>COMPLIANCE RATE</span>
                <CheckCircle2 className="w-4 h-4" />
              </div>
              <div className="mt-2 text-3xl font-bold text-emerald-700">{stats.compliance_rate_pct}%</div>
              <div className="text-xs text-slate-500">{stats.compliant_count} compliant</div>
            </div>
            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
              <div className="flex items-center justify-between text-rose-600 text-xs font-medium">
                <span>NON-COMPLIANT</span>
                <AlertTriangle className="w-4 h-4" />
              </div>
              <div className="mt-2 text-3xl font-bold text-rose-700">{stats.non_compliant_count}</div>
            </div>
            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
              <div className="flex items-center justify-between text-amber-600 text-xs font-medium">
                <span>NEEDS REVIEW</span>
                <Clock className="w-4 h-4" />
              </div>
              <div className="mt-2 text-3xl font-bold text-amber-700">{stats.needs_review_count}</div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900 mb-4">Violations by Legal Metrology Rule</h2>
              {stats.violation_breakdown.length === 0 ? (
                <p className="text-sm text-slate-500 py-12 text-center">No rule violations recorded yet.</p>
              ) : (
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={stats.violation_breakdown}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="rule_code" tick={{ fontSize: 12 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Bar dataKey="violations" fill="#ef4444" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-base font-semibold text-slate-900">Recent Inspections</h2>
                <Link href="/repository" className="text-xs font-medium text-emerald-600 hover:underline">
                  View all
                </Link>
              </div>
              <div className="divide-y divide-slate-100">
                {stats.recent_inspections.map((item) => (
                  <Link
                    key={item.id}
                    href={`/inspections/${item.id}`}
                    className="py-3 flex items-center justify-between gap-3 hover:bg-slate-50 px-2 rounded transition"
                  >
                    <div className="min-w-0">
                      <div className="font-medium text-sm text-slate-900 truncate">{item.product_name}</div>
                      <div className="text-xs text-slate-500">
                        {item.reference_code} • {item.source_type.toUpperCase()} • Score {item.compliance_score}
                      </div>
                    </div>
                    <StatusBadge status={item.status} />
                  </Link>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
