import React from "react";

export function StatusBadge({ status }: { status: string }) {
  const s = status.toLowerCase();
  const styles =
    s === "compliant" || s === "pass"
      ? "bg-emerald-50 text-emerald-700 border-emerald-200"
      : s === "needs_review" || s === "warning"
        ? "bg-amber-50 text-amber-700 border-amber-200"
        : "bg-rose-50 text-rose-700 border-rose-200";
  const label = s.replace("_", " ").toUpperCase();
  return <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${styles}`}>{label}</span>;
}
