import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { GitCompare, PlusCircle, MinusCircle, Edit3 } from "lucide-react";
import { apiFetch } from "../lib/api";
import type { DocumentItem } from "../types";

interface CompareResult {
  summary: string;
  similarity_ratio: number;
  counts: { added: number; removed: number; changed: number };
  added: Array<{ text: string; citation: string }>;
  removed: Array<{ text: string; citation: string }>;
  changed: Array<{ before: string; after: string; citation_before: string; citation_after: string }>;
}

export function ComparePage() {
  const { data: docs = [] } = useQuery({
    queryKey: ["documents"],
    queryFn: () => apiFetch<DocumentItem[]>("/documents"),
  });
  const [docAId, setDocAId] = useState("");
  const [docBId, setDocBId] = useState("");
  const [result, setResult] = useState<CompareResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runCompare = async () => {
    if (!docAId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch<CompareResult>("/automation/compare", {
        method: "POST",
        body: JSON.stringify({
          doc_a_id: docAId,
          doc_b_id: docBId || docAId,
        }),
      });
      setResult(data);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
          <GitCompare className="h-6 w-6 text-indigo-600" /> Cross-Version Document Comparison
        </h1>
        <p className="text-sm text-slate-500">
          Select a versioned document (e.g., Employee Handbook, Meridian MSA, Security Architecture) to diff v1 vs v2, or compare two different documents.
        </p>
      </div>

      <div className="card p-5 grid gap-4 md:grid-cols-3 items-end">
        <div>
          <label className="mb-1 block text-xs font-medium">Primary Document (v1 / A)</label>
          <select value={docAId} onChange={(e) => setDocAId(e.target.value)} className="input-field">
            <option value="">Choose document...</option>
            {docs.map((d) => (
              <option key={d.id} value={d.id}>{d.title} (v{d.current_version})</option>
            ))}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium">Compare Against (optional B)</label>
          <select value={docBId} onChange={(e) => setDocBId(e.target.value)} className="input-field">
            <option value="">Auto-diff previous version (v1 vs v2)</option>
            {docs.map((d) => (
              <option key={d.id} value={d.id}>{d.title} (v{d.current_version})</option>
            ))}
          </select>
        </div>
        <button onClick={runCompare} disabled={!docAId || loading} className="btn-primary">
          {loading ? "Comparing..." : "Run Diff"}
        </button>
      </div>

      {error && <div className="rounded-lg bg-rose-50 dark:bg-rose-950/40 p-3 text-xs text-rose-700">{error}</div>}

      {result && (
        <div className="space-y-4">
          <div className="card p-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm font-medium">{result.summary}</p>
            <div className="flex gap-2 text-xs font-semibold">
              <span className="rounded-full bg-emerald-100 text-emerald-800 px-2.5 py-1">+{result.counts.added} Added</span>
              <span className="rounded-full bg-rose-100 text-rose-800 px-2.5 py-1">-{result.counts.removed} Removed</span>
              <span className="rounded-full bg-amber-100 text-amber-800 px-2.5 py-1">~{result.counts.changed} Changed</span>
            </div>
          </div>

          {result.changed.length > 0 && (
            <div className="card p-5 space-y-3">
              <h2 className="text-sm font-semibold flex items-center gap-1.5 text-amber-700 dark:text-amber-400">
                <Edit3 className="h-4 w-4" /> Modified Clauses
              </h2>
              {result.changed.map((c, i) => (
                <div key={i} className="grid gap-2 md:grid-cols-2 rounded-lg border border-slate-200 dark:border-slate-800 p-3 text-xs">
                  <div className="rounded bg-rose-50 dark:bg-rose-950/30 p-2">
                    <div className="font-mono text-[10px] text-rose-600 mb-1">{c.citation_before}</div>
                    {c.before}
                  </div>
                  <div className="rounded bg-emerald-50 dark:bg-emerald-950/30 p-2">
                    <div className="font-mono text-[10px] text-emerald-600 mb-1">{c.citation_after}</div>
                    {c.after}
                  </div>
                </div>
              ))}
            </div>
          )}

          {result.added.length > 0 && (
            <div className="card p-5 space-y-2">
              <h2 className="text-sm font-semibold flex items-center gap-1.5 text-emerald-700 dark:text-emerald-400">
                <PlusCircle className="h-4 w-4" /> Added Clauses
              </h2>
              {result.added.map((a, i) => (
                <div key={i} className="rounded-lg bg-emerald-50 dark:bg-emerald-950/30 p-3 text-xs">
                  <span className="font-mono text-[10px] text-emerald-700 mr-2">{a.citation}</span>
                  {a.text}
                </div>
              ))}
            </div>
          )}

          {result.removed.length > 0 && (
            <div className="card p-5 space-y-2">
              <h2 className="text-sm font-semibold flex items-center gap-1.5 text-rose-700 dark:text-rose-400">
                <MinusCircle className="h-4 w-4" /> Removed Clauses
              </h2>
              {result.removed.map((r, i) => (
                <div key={i} className="rounded-lg bg-rose-50 dark:bg-rose-950/30 p-3 text-xs">
                  <span className="font-mono text-[10px] text-rose-700 mr-2">{r.citation}</span>
                  {r.text}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
