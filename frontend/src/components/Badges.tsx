import React from "react";
import { CheckCircle2, AlertTriangle, XCircle, Shield, Clock } from "lucide-react";

export function StatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    Indexed: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300",
    Completed: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300",
    Approved: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300",
    Queued: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
    Parsing: "bg-blue-100 text-blue-800 dark:bg-blue-950/60 dark:text-blue-300",
    Embedding: "bg-indigo-100 text-indigo-800 dark:bg-indigo-950/60 dark:text-indigo-300",
    Running: "bg-blue-100 text-blue-800 dark:bg-blue-950/60 dark:text-blue-300",
    "Pending Approval": "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300",
    Pending: "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300",
    Failed: "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300",
    Rejected: "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300",
  };
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ${styles[status] || styles.Queued}`}>
      {status === "Pending Approval" && <Clock className="h-3 w-3" />}
      {status}
    </span>
  );
}

export function SensitivityBadge({ level }: { level: string }) {
  const styles: Record<string, string> = {
    Public: "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800",
    Internal: "bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-950/40 dark:text-sky-300 dark:border-sky-800",
    Confidential: "bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800",
    Restricted: "bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-950/40 dark:text-rose-300 dark:border-rose-800",
  };
  return (
    <span className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium ${styles[level] || styles.Internal}`}>
      <Shield className="h-3 w-3" />
      {level}
    </span>
  );
}

export function VerificationBadge({ status, confidence }: { status: string | null; confidence: number | null }) {
  if (!status) return null;
  const pct = confidence != null ? `${Math.round(confidence * 100)}%` : "";
  if (status === "Verified") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 dark:bg-emerald-950/60 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 dark:text-emerald-300">
        <CheckCircle2 className="h-3.5 w-3.5" /> Verified {pct}
      </span>
    );
  }
  if (status === "Partially Verified") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 dark:bg-amber-950/60 px-2.5 py-0.5 text-xs font-semibold text-amber-800 dark:text-amber-300">
        <AlertTriangle className="h-3.5 w-3.5" /> Partially Verified {pct}
      </span>
    );
  }
  if (status === "No Evidence") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 dark:bg-slate-800 px-2.5 py-0.5 text-xs font-semibold text-slate-700 dark:text-slate-300">
        <Shield className="h-3.5 w-3.5" /> No Authorized Evidence
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 dark:bg-rose-950/60 px-2.5 py-0.5 text-xs font-semibold text-rose-800 dark:text-rose-300">
      <XCircle className="h-3.5 w-3.5" /> Unverified {pct}
    </span>
  );
}
