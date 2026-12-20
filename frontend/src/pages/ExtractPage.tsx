import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileJson, Download } from "lucide-react";
import { apiFetch } from "../lib/api";
import type { DocumentItem } from "../types";

const PRESETS: Record<string, object> = {
  Contract: {
    type: "object",
    properties: {
      parties: { type: "string" },
      effective_date: { type: "string" },
      term: { type: "string" },
      total_contract_value: { type: "string" },
      uptime_sla: { type: "string" },
    },
  },
  NDA: {
    type: "object",
    properties: {
      agreement_reference: { type: "string" },
      effective_date: { type: "string" },
      disclosing_party: { type: "string" },
      receiving_party: { type: "string" },
      governing_law: { type: "string" },
      confidentiality_term: { type: "string" },
    },
  },
  Policy: {
    type: "object",
    properties: {
      annual_leave: { type: "string" },
      stipend_amount: { type: "string" },
      notice_period: { type: "string" },
    },
  },
};

interface ExtractResult {
  extracted_data: Record<string, unknown>;
  citations: Record<string, string>;
  csv_export: string;
  model_used: string;
}

export function ExtractPage() {
  const { data: docs = [] } = useQuery({
    queryKey: ["documents"],
    queryFn: () => apiFetch<DocumentItem[]>("/documents"),
  });
  const [docId, setDocId] = useState("");
  const [schemaText, setSchemaText] = useState(JSON.stringify(PRESETS.Contract, null, 2));
  const [result, setResult] = useState<ExtractResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runExtract = async () => {
    if (!docId) return;
    setLoading(true);
    setError(null);
    try {
      const schema = JSON.parse(schemaText);
      const res = await apiFetch<ExtractResult>("/automation/extract", {
        method: "POST",
        body: JSON.stringify({ document_id: docId, json_schema: schema }),
      });
      setResult(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const downloadCsv = () => {
    if (!result?.csv_export) return;
    const blob = new Blob([result.csv_export], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "extracted_fields.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
          <FileJson className="h-6 w-6 text-indigo-600" /> Structured Data Extraction
        </h1>
        <p className="text-sm text-slate-500">Supply a JSON Schema to extract cited structured fields and export as JSON or CSV.</p>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="card p-5 space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium">Target Document</label>
            <select value={docId} onChange={(e) => setDocId(e.target.value)} className="input-field">
              <option value="">Choose document...</option>
              {docs.map((d) => (
                <option key={d.id} value={d.id}>{d.title} (v{d.current_version})</option>
              ))}
            </select>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <span className="text-slate-500">Presets:</span>
            {Object.entries(PRESETS).map(([name, obj]) => (
              <button key={name} onClick={() => setSchemaText(JSON.stringify(obj, null, 2))} className="btn-secondary !py-1 !px-2.5 text-xs">
                {name}
              </button>
            ))}
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">JSON Schema</label>
            <textarea
              rows={11}
              value={schemaText}
              onChange={(e) => setSchemaText(e.target.value)}
              className="input-field font-mono text-xs"
            />
          </div>
          <button onClick={runExtract} disabled={!docId || loading} className="btn-primary w-full">
            {loading ? "Extracting..." : "Extract Structured JSON"}
          </button>
          {error && <div className="rounded-lg bg-rose-50 dark:bg-rose-950/40 p-3 text-xs text-rose-700">{error}</div>}
        </div>

        <div className="card p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Extraction Output</h2>
            {result && (
              <button onClick={downloadCsv} className="btn-secondary !py-1 !px-3 text-xs">
                <Download className="h-3.5 w-3.5" /> Export CSV
              </button>
            )}
          </div>
          {!result ? (
            <p className="text-sm text-slate-400">Run extraction to see structured fields and citations.</p>
          ) : (
            <div className="space-y-4">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500">
                  <tr>
                    <th className="px-3 py-2">Field</th>
                    <th className="px-3 py-2">Value</th>
                    <th className="px-3 py-2">Citation</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {Object.entries(result.extracted_data).map(([k, v]) => (
                    <tr key={k}>
                      <td className="px-3 py-2 font-mono font-semibold">{k}</td>
                      <td className="px-3 py-2">{v == null ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v)}</td>
                      <td className="px-3 py-2 text-indigo-600 dark:text-indigo-400 font-mono text-[11px]">{result.citations[k] || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <pre className="rounded-lg bg-slate-950 text-slate-100 p-3 text-xs overflow-auto max-h-60">
                {JSON.stringify(result.extracted_data, null, 2)}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
