"use client";

import React from "react";
import { FoodComplianceAssessment } from "@/lib/api";

interface Props {
  activeTab: "profile" | "ingredients" | "nutrition" | "regulatory";
  assessment: FoodComplianceAssessment;
}

const STATUS_PILL: Record<string, string> = {
  pass: "bg-emerald-50 text-emerald-700 border-emerald-200",
  present: "bg-emerald-50 text-emerald-700 border-emerald-200",
  warning: "bg-amber-50 text-amber-700 border-amber-200",
  partial: "bg-amber-50 text-amber-700 border-amber-200",
  not_in_url_listing: "bg-amber-50 text-amber-700 border-amber-200",
  fail: "bg-rose-50 text-rose-700 border-rose-200",
  missing: "bg-rose-50 text-rose-700 border-rose-200",
  prohibited: "bg-rose-50 text-rose-700 border-rose-200",
  exempt: "bg-slate-100 text-slate-600 border-slate-200",
  exempt_url: "bg-slate-100 text-slate-600 border-slate-200",
  informational_only: "bg-indigo-50 text-indigo-700 border-indigo-200",
  unverified: "bg-amber-50 text-amber-700 border-amber-200",
};

function badgeClass(status: string) {
  return STATUS_PILL[status.toLowerCase()] || "bg-slate-100 text-slate-700 border-slate-200";
}

export function FoodAuditTabs({ activeTab, assessment }: Props) {
  const { profile, ingredients, nutrition, regulatory_matrix, narratives } = assessment;

  if (activeTab === "profile") {
    return (
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
        <div>
          <h2 className="text-base font-bold text-slate-900">20-Field Structured Product Profile</h2>
          {narratives.executive_summary && (
            <p className="text-xs text-slate-600 mt-1 leading-relaxed">{narratives.executive_summary}</p>
          )}
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left border-collapse">
            <thead>
              <tr className="bg-slate-900 text-white">
                <th className="p-2.5 w-10">#</th>
                <th className="p-2.5 w-52">Attribute</th>
                <th className="p-2.5">Extracted / Verified Value</th>
                <th className="p-2.5 w-40">Status & Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {profile.map((f) => (
                <tr key={f.field_key} className="hover:bg-slate-50">
                  <td className="p-2.5 font-mono text-slate-500">{f.index}</td>
                  <td className="p-2.5 font-semibold text-slate-900">{f.label}</td>
                  <td className="p-2.5 text-slate-700 break-words max-w-md">{f.value || "-"}</td>
                  <td className="p-2.5">
                    <span className={`inline-block px-2 py-0.5 rounded border text-[11px] font-medium ${badgeClass(f.status)}`}>
                      {f.status} ({f.source_panel})
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  if (activeTab === "ingredients") {
    const combinedAdditives = [
      ...ingredients.colours_detected.filter((c) => c.status === "prohibited" || c.status === "prohibited_in_category"),
      ...ingredients.additives_detected,
    ];
    return (
      <div className="space-y-4">
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
          <h2 className="text-base font-bold text-slate-900">Ingredient, Additive & Allergen Verification</h2>
          {narratives.ingredient_narrative && (
            <p className="text-xs text-slate-700 leading-relaxed bg-slate-50 p-3 rounded border border-slate-100">
              {narratives.ingredient_narrative}
            </p>
          )}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="p-3 rounded-lg border border-slate-200">
              <div className="text-slate-500">Ordering Check</div>
              <div className="font-bold text-slate-900 mt-0.5 uppercase">{ingredients.ordering_status}</div>
            </div>
            <div className="p-3 rounded-lg border border-slate-200">
              <div className="text-slate-500">Declared % Sum</div>
              <div className="font-bold text-slate-900 mt-0.5">
                {ingredients.percentage_sum !== null ? `${ingredients.percentage_sum}%` : "-"} ({ingredients.percentage_sum_status})
              </div>
            </div>
            <div className="p-3 rounded-lg border border-slate-200">
              <div className="text-slate-500">QUID Missing</div>
              <div className="font-bold text-slate-900 mt-0.5">
                {ingredients.quid_missing_ingredients.length ? ingredients.quid_missing_ingredients.join(", ") : "None"}
              </div>
            </div>
            <div className="p-3 rounded-lg border border-slate-200">
              <div className="text-slate-500">Claim Conflicts</div>
              <div className="font-bold text-rose-700 mt-0.5">{ingredients.claim_conflicts.length}</div>
            </div>
          </div>

          {ingredients.claim_conflicts.length > 0 && (
            <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800 space-y-1">
              <div className="font-bold">Ingredient vs. Claim Contradictions:</div>
              {ingredients.claim_conflicts.map((c, i) => (
                <div key={i}>• <strong>{c.claim}:</strong> {c.conflict}</div>
              ))}
            </div>
          )}

          {ingredients.items.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse">
                <thead>
                  <tr className="bg-slate-800 text-white">
                    <th className="p-2 w-14">Rank</th>
                    <th className="p-2">Ingredient</th>
                    <th className="p-2 w-28">Declared %</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {ingredients.items.map((it) => (
                    <tr key={it.rank}>
                      <td className="p-2 font-mono text-slate-500">#{it.rank}</td>
                      <td className="p-2 text-slate-800">{it.raw}</td>
                      <td className="p-2 font-semibold">{it.percentage !== null ? `${it.percentage}%` : "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
          <h3 className="text-sm font-bold text-slate-900">Additives, Colours, Sweeteners, Preservatives & Allergens</h3>
          {combinedAdditives.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse">
                <thead>
                  <tr className="bg-slate-800 text-white">
                    <th className="p-2 w-24">INS Code</th>
                    <th className="p-2">Substance</th>
                    <th className="p-2">Class</th>
                    <th className="p-2">Regulatory Note</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {combinedAdditives.map((ad, i) => (
                    <tr key={i}>
                      <td className="p-2 font-mono font-semibold">{ad.ins}</td>
                      <td className="p-2 font-medium text-slate-900">{ad.name}</td>
                      <td className="p-2 text-slate-600">{ad.type}</td>
                      <td className="p-2">
                        <span className={`inline-block px-2 py-0.5 rounded border ${badgeClass(ad.status)}`}>
                          {ad.details || ad.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-xs text-slate-500">No regulated INS additives, synthetic colours, or preservatives detected.</p>
          )}

          <div className="text-xs text-slate-700 bg-slate-50 p-3 rounded border border-slate-100 space-y-1">
            <div><strong>Allergens Detected in Ingredients:</strong> {ingredients.inferred_allergens.join(", ") || "None"}</div>
            <div><strong>Explicit Allergen Statement:</strong> {ingredients.explicit_allergen_declaration || "None detected"}</div>
            {ingredients.missing_allergen_declarations.length > 0 && (
              <div className="text-amber-700 font-semibold">
                Missing Allergen Notice for: {ingredients.missing_allergen_declarations.join(", ")}
              </div>
            )}
          </div>
        </div>
      </div>
    );
  }

  if (activeTab === "nutrition") {
    const metricList = Object.values(nutrition.metrics || {});
    return (
      <div className="space-y-4">
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
          <h2 className="text-base font-bold text-slate-900">Nutritional Facts (12 Parameters) & Schedule I Claims</h2>
          {narratives.nutrition_narrative && (
            <p className="text-xs text-slate-700 leading-relaxed bg-slate-50 p-3 rounded border border-slate-100">
              {narratives.nutrition_narrative}
            </p>
          )}
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
            <div className="p-2.5 rounded border border-slate-200">
              <div className="text-slate-500">Serving Size</div>
              <div className="font-bold text-slate-900">{nutrition.serving_size || "-"}</div>
            </div>
            <div className="p-2.5 rounded border border-slate-200">
              <div className="text-slate-500">Servings / Package</div>
              <div className="font-bold text-slate-900">{nutrition.servings_per_package ?? "-"}</div>
            </div>
            <div className="p-2.5 rounded border border-slate-200">
              <div className="text-slate-500">Panel Exemption Status</div>
              <div className="font-bold text-slate-900 uppercase">{nutrition.panel_status}</div>
            </div>
          </div>

          {nutrition.arithmetic_errors.length > 0 && (
            <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800">
              {nutrition.arithmetic_errors.map((e, i) => <div key={i}>• {e}</div>)}
            </div>
          )}

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="bg-slate-800 text-white">
                  <th className="p-2">Nutrient</th>
                  <th className="p-2">Per 100 {nutrition.is_liquid ? "ml" : "g"}</th>
                  <th className="p-2">Per Serve</th>
                  <th className="p-2">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {metricList.map((m) => (
                  <tr key={m.label}>
                    <td className="p-2 font-semibold text-slate-900">{m.label}</td>
                    <td className="p-2">{m.per_100 !== null ? `${m.per_100} ${m.unit}` : "-"}</td>
                    <td className="p-2">{m.per_serve !== null ? `${m.per_serve} ${m.unit}` : "-"}</td>
                    <td className="p-2 text-slate-500">{m.derived_from_serve ? "Derived from per-serve" : "Direct"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
          <h3 className="text-sm font-bold text-slate-900">Nutrition & Health Claim Substantiation (FSSAI Claims 2018)</h3>
          {nutrition.claims_verified.length === 0 ? (
            <p className="text-xs text-slate-500">No regulated nutrient-content claims (High Protein, Low Fat, Sugar Free, No Added Sugar, High Fibre, Low Sodium) detected.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse">
                <thead>
                  <tr className="bg-slate-900 text-white">
                    <th className="p-2">Claim</th>
                    <th className="p-2">Statutory Threshold</th>
                    <th className="p-2">Measured Value</th>
                    <th className="p-2">Outcome</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {nutrition.claims_verified.map((c, i) => (
                    <tr key={i}>
                      <td className="p-2 font-semibold text-slate-900">{c.claim}</td>
                      <td className="p-2 text-slate-600">{c.threshold}</td>
                      <td className="p-2 text-slate-800">{c.measured}</td>
                      <td className="p-2">
                        <span className={`inline-block px-2 py-0.5 rounded border font-semibold uppercase ${badgeClass(c.status)}`}>
                          {c.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
      <div>
        <h2 className="text-base font-bold text-slate-900">Indian Government Regulatory Verification Matrix</h2>
        {narratives.regulatory_narrative && (
          <p className="text-xs text-slate-600 mt-1 leading-relaxed">{narratives.regulatory_narrative}</p>
        )}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-xs text-left border-collapse">
          <thead>
            <tr className="bg-slate-900 text-white">
              <th className="p-2.5 w-52">Regulation & Clause</th>
              <th className="p-2.5 w-28">Effective Date</th>
              <th className="p-2.5 w-32">Legal Status</th>
              <th className="p-2.5">Outcome, Exemptions & Finding</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {regulatory_matrix.map((row) => (
              <tr key={row.rule_id} className={row.legal_status === "upcoming_draft" ? "bg-indigo-50/40" : ""}>
                <td className="p-2.5 align-top">
                  <div className="font-semibold text-slate-900">{row.regulation_name}</div>
                  <div className="text-slate-500 mt-0.5">{row.clause_or_schedule}</div>
                </td>
                <td className="p-2.5 align-top font-mono text-slate-700">{row.effective_date}</td>
                <td className="p-2.5 align-top">
                  <span
                    className={`inline-block px-2 py-0.5 rounded border text-[11px] font-semibold ${
                      row.legal_status === "upcoming_draft"
                        ? "bg-indigo-100 text-indigo-800 border-indigo-300"
                        : "bg-slate-100 text-slate-800 border-slate-300"
                    }`}
                  >
                    {row.legal_status === "upcoming_draft" ? "DRAFT / NOT EFFECTIVE" : "ENFORCEABLE"}
                  </span>
                </td>
                <td className="p-2.5 align-top space-y-1">
                  <div>
                    <span className={`inline-block px-2 py-0.5 rounded border text-[11px] font-semibold uppercase ${badgeClass(row.evaluation_status)}`}>
                      {row.evaluation_status}
                    </span>
                    <span className="ml-2 text-slate-800">{row.finding_summary}</span>
                  </div>
                  <div className="text-[11px] text-slate-500">
                    <strong>Proviso:</strong> {row.exemptions_and_provisos}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
