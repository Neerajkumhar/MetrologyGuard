"use client";

import React, { useEffect, useState } from "react";
import { apiFetch, UserPublic } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface RuleCfg {
  id: number;
  rule_code: string;
  rule_name: string;
  weight_critical: number;
  weight_warning: number;
  is_enabled: boolean;
}

interface SysSettings {
  min_blur_variance: number;
  min_contrast_score: number;
  min_font_ratio_pct: number;
  min_ocr_confidence: number;
}

export default function AdminPage() {
  const { user, loading } = useAuth();
  const [users, setUsers] = useState<UserPublic[]>([]);
  const [rules, setRules] = useState<RuleCfg[]>([]);
  const [settings, setSettings] = useState<SysSettings | null>(null);
  const [newName, setNewName] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newBadge, setNewBadge] = useState("LMO-25");
  const [newRole, setNewRole] = useState<"inspector" | "admin">("inspector");
  const [msg, setMsg] = useState<string | null>(null);

  const loadAll = () => {
    Promise.all([
      apiFetch<UserPublic[]>("/api/admin/users"),
      apiFetch<RuleCfg[]>("/api/admin/rules"),
      apiFetch<SysSettings>("/api/admin/settings"),
    ])
      .then(([u, r, s]) => {
        setUsers(u);
        setRules(r);
        setSettings(s);
      })
      .catch((e) => setMsg(e.message));
  };

  useEffect(() => {
    if (user?.role === "admin") loadAll();
  }, [user]);

  if (loading || !user) return null;
  if (user.role !== "admin") {
    return <div className="p-8 text-center text-rose-600 font-semibold">Admin privileges required.</div>;
  }

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiFetch("/api/admin/users", {
        method: "POST",
        body: JSON.stringify({
          name: newName,
          email: newEmail,
          password: newPassword,
          role: newRole,
          badge_id: newBadge,
        }),
      });
      setNewName("");
      setNewEmail("");
      setNewPassword("");
      setMsg("Officer account created.");
      loadAll();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Failed to create user");
    }
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    try {
      const updated = await apiFetch<SysSettings>("/api/admin/settings", {
        method: "PATCH",
        body: JSON.stringify(settings),
      });
      setSettings(updated);
      setMsg("Global readability thresholds updated.");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Failed to save settings");
    }
  };

  const handleSaveRule = async (r: RuleCfg) => {
    try {
      await apiFetch(`/api/admin/rules/${r.rule_code}`, {
        method: "PATCH",
        body: JSON.stringify({
          weight_critical: r.weight_critical,
          weight_warning: r.weight_warning,
          is_enabled: r.is_enabled,
        }),
      });
      setMsg(`Saved ${r.rule_code} weights.`);
      loadAll();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Failed to update rule");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Admin Console</h1>
        <p className="text-sm text-slate-500">Manage enforcement officer accounts, rule penalty weights, and readability thresholds.</p>
      </div>

      {msg && <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm">{msg}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Users */}
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4">
          <h2 className="text-base font-semibold">Enforcement Officers</h2>
          <form onSubmit={handleCreateUser} className="grid grid-cols-2 gap-2 bg-slate-50 p-3 rounded-lg border border-slate-200">
            <input required placeholder="Full Name" value={newName} onChange={(e) => setNewName(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-sm bg-white" />
            <input required type="email" placeholder="Email" value={newEmail} onChange={(e) => setNewEmail(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-sm bg-white" />
            <input required type="password" placeholder="Password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-sm bg-white" />
            <input required placeholder="Badge ID" value={newBadge} onChange={(e) => setNewBadge(e.target.value)} className="px-2.5 py-1.5 rounded border border-slate-300 text-sm bg-white" />
            <select value={newRole} onChange={(e) => setNewRole(e.target.value as "inspector" | "admin")} className="px-2.5 py-1.5 rounded border border-slate-300 text-sm bg-white">
              <option value="inspector">Inspector</option>
              <option value="admin">Admin</option>
            </select>
            <button type="submit" className="px-3 py-1.5 rounded bg-slate-900 text-white text-xs font-semibold">
              Add Officer
            </button>
          </form>

          <div className="divide-y divide-slate-100 text-sm">
            {users.map((u) => (
              <div key={u.id} className="py-2 flex items-center justify-between">
                <div>
                  <div className="font-medium">{u.name}</div>
                  <div className="text-xs text-slate-500">
                    {u.email} • {u.role.toUpperCase()} • {u.badge_id}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      await apiFetch(`/api/admin/users/${u.id}`, {
                        method: "PATCH",
                        body: JSON.stringify({ is_active: !u.is_active }),
                      });
                      loadAll();
                    } catch (err) {
                      setMsg(err instanceof Error ? err.message : "Failed to update user");
                    }
                  }}
                  className={`px-2.5 py-1 rounded text-xs font-semibold ${
                    u.is_active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"
                  }`}
                >
                  {u.is_active ? "Active" : "Disabled"}
                </button>
              </div>
            ))}
          </div>
        </div>

        {/* Readability Thresholds + Rule Weights */}
        <div className="space-y-6">
          {settings && (
            <form onSubmit={handleSaveSettings} className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-3">
              <h2 className="text-base font-semibold">Global Readability Thresholds</h2>
              <div className="grid grid-cols-2 gap-3 text-sm">
                <div>
                  <label className="block text-xs text-slate-600 mb-1">Min Blur Variance</label>
                  <input
                    type="number"
                    step="1"
                    value={settings.min_blur_variance}
                    onChange={(e) => setSettings({ ...settings, min_blur_variance: Number(e.target.value) })}
                    className="w-full px-3 py-1.5 rounded border border-slate-300"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-600 mb-1">Min Contrast Score</label>
                  <input
                    type="number"
                    step="1"
                    value={settings.min_contrast_score}
                    onChange={(e) => setSettings({ ...settings, min_contrast_score: Number(e.target.value) })}
                    className="w-full px-3 py-1.5 rounded border border-slate-300"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-600 mb-1">Min Font Ratio (%)</label>
                  <input
                    type="number"
                    step="0.1"
                    value={settings.min_font_ratio_pct}
                    onChange={(e) => setSettings({ ...settings, min_font_ratio_pct: Number(e.target.value) })}
                    className="w-full px-3 py-1.5 rounded border border-slate-300"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-600 mb-1">Min OCR Confidence</label>
                  <input
                    type="number"
                    step="0.05"
                    min="0"
                    max="1"
                    value={settings.min_ocr_confidence}
                    onChange={(e) => setSettings({ ...settings, min_ocr_confidence: Number(e.target.value) })}
                    className="w-full px-3 py-1.5 rounded border border-slate-300"
                  />
                </div>
              </div>
              <button type="submit" className="px-4 py-2 rounded-lg bg-emerald-600 text-white text-xs font-semibold">
                Save Thresholds
              </button>
            </form>
          )}

          <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-3">
            <h2 className="text-base font-semibold">Rule Penalty Weights</h2>
            <div className="divide-y divide-slate-100 text-xs">
              {rules.map((r, idx) => (
                <div key={r.rule_code} className="py-2 flex flex-wrap items-center justify-between gap-2">
                  <div className="font-medium min-w-[180px]">
                    {r.rule_code} — {r.rule_name}
                  </div>
                  <div className="flex items-center gap-2">
                    <label className="flex items-center gap-1">
                      <span>Crit:</span>
                      <input
                        type="number"
                        min={0}
                        max={100}
                        value={r.weight_critical}
                        onChange={(e) => {
                          const next = [...rules];
                          next[idx] = { ...r, weight_critical: Number(e.target.value) };
                          setRules(next);
                        }}
                        className="w-12 px-1.5 py-0.5 rounded border border-slate-300"
                      />
                    </label>
                    <label className="flex items-center gap-1">
                      <span>Warn:</span>
                      <input
                        type="number"
                        min={0}
                        max={100}
                        value={r.weight_warning}
                        onChange={(e) => {
                          const next = [...rules];
                          next[idx] = { ...r, weight_warning: Number(e.target.value) };
                          setRules(next);
                        }}
                        className="w-12 px-1.5 py-0.5 rounded border border-slate-300"
                      />
                    </label>
                    <button
                      type="button"
                      onClick={() => handleSaveRule(r)}
                      className="px-2 py-0.5 rounded bg-slate-900 text-white font-semibold"
                    >
                      Save
                    </button>
                    <button
                      type="button"
                      onClick={() => handleSaveRule({ ...r, is_enabled: !r.is_enabled })}
                      className={`px-2 py-0.5 rounded font-semibold ${
                        r.is_enabled ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"
                      }`}
                    >
                      {r.is_enabled ? "Enabled" : "Muted"}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
