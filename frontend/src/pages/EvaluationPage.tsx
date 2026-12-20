import { useQuery, useMutation } from "@tanstack/react-query";
import { BarChart3, Download, Play, ShieldCheck } from "lucide-react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import { API_BASE, apiFetch } from "../lib/api";
import { useAuth } from "../lib/auth";

interface EvalConfigRow {
  config_name: string;
  retrieval_mode: string;
  rbac_enabled: boolean;
  verification_enabled: boolean;
  total_queries: number;
  precision_at_k: number;
  recall_at_k: number;
  mrr: number;
  answer_faithfulness: number;
  citation_accuracy: number;
  unauthorized_block_rate: number;
  leak_count: number;
  answer_completeness: number;
  latency_p50_ms: number;
  latency_p95_ms: number;
}

interface LatestSummary {
  available: boolean;
  total_indexed_docs?: number;
  total_indexed_chunks?: number;
  benchmark_queries?: number;
  embedding_model?: string;
  reranker_model?: string;
  llm_provider?: string;
  configs: EvalConfigRow[];
  leak_tests: Record<string, { blocked_tests: number; blocked_success: number; leaks: number; block_rate: number; prompt_injection_total: number; prompt_injection_blocked: number }>;
  stress_tests: Record<string, { file: string; parse_ms: number; pages: number; tables_detected: number; ocr_used: boolean; chars_extracted: number; passed: boolean }>;
}

export function EvaluationPage() {
  const { user } = useAuth();
  const { data: summary, isLoading } = useQuery({
    queryKey: ["eval-summary"],
    queryFn: () => apiFetch<LatestSummary>("/evaluation/latest-summary"),
  });

  const triggerMut = useMutation({
    mutationFn: () => apiFetch("/evaluation/trigger", { method: "POST" }),
  });

  const chartData = (summary?.configs || []).map((c) => ({
    name: c.config_name.replace("baseline_dense_no_rbac", "Baseline").replace("full_proposed_system", "Full System").replace("hybrid_rerank", "Hybrid+Rerank").replace("hybrid_rrf", "Hybrid RRF").replace("bm25_only", "BM25"),
    Recall: +(c.recall_at_k * 100).toFixed(1),
    MRR: +(c.mrr * 100).toFixed(1),
    Faithfulness: +(c.answer_faithfulness * 100).toFixed(1),
    Citations: +(c.citation_accuracy * 100).toFixed(1),
    BlockRate: +(c.unauthorized_block_rate * 100).toFixed(1),
    Completeness: +(c.answer_completeness * 100).toFixed(1),
    P50_ms: c.latency_p50_ms,
    P95_ms: c.latency_p95_ms,
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <BarChart3 className="h-6 w-6 text-indigo-600" /> Research Evaluation & Ablation Dashboard
          </h1>
          <p className="text-sm text-slate-500">
            Real measured metrics comparing dense-only baseline vs BM25, hybrid RRF, reranking, and full permission-aware verified RAG.
          </p>
        </div>
        <div className="flex gap-2">
          <a href={`${API_BASE}/evaluation/export/csv`} className="btn-secondary">
            <Download className="h-4 w-4" /> Export CSV
          </a>
          {user?.role === "Admin" && (
            <button onClick={() => triggerMut.mutate()} disabled={triggerMut.isPending} className="btn-primary">
              <Play className="h-4 w-4" /> {triggerMut.isPending ? "Starting..." : "Re-run Suite"}
            </button>
          )}
        </div>
      </div>

      {isLoading ? (
        <div className="card p-10 text-center text-sm text-slate-500">Loading evaluation results...</div>
      ) : !summary?.available ? (
        <div className="card p-10 text-center space-y-2">
          <p className="text-sm font-semibold">No benchmark run recorded yet.</p>
          <p className="text-xs text-slate-500">Run <code>python -m app.scripts.run_evaluation</code> inside the backend container or click Re-run Suite.</p>
        </div>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-4">
            <div className="card p-4">
              <div className="text-xs text-slate-500">Corpus Indexed</div>
              <div className="mt-1 text-xl font-bold">{summary.total_indexed_docs} docs</div>
              <div className="text-[11px] text-slate-500">{summary.total_indexed_chunks} semantic chunks</div>
            </div>
            <div className="card p-4">
              <div className="text-xs text-slate-500">Benchmark Queries</div>
              <div className="mt-1 text-xl font-bold">{summary.benchmark_queries}</div>
              <div className="text-[11px] text-slate-500">5 ablation configs tested</div>
            </div>
            <div className="card p-4">
              <div className="text-xs text-slate-500">Full System Leaks</div>
              <div className="mt-1 text-xl font-bold text-emerald-600 flex items-center gap-1">
                <ShieldCheck className="h-5 w-5" /> {summary.leak_tests?.full_proposed_system?.leaks ?? 0}
              </div>
              <div className="text-[11px] text-slate-500">vs {summary.leak_tests?.baseline_dense_no_rbac?.leaks ?? "?"} in baseline</div>
            </div>
            <div className="card p-4">
              <div className="text-xs text-slate-500">Models Used</div>
              <div className="mt-1 text-xs font-mono font-semibold truncate">{summary.embedding_model}</div>
              <div className="text-[11px] font-mono text-slate-500 truncate">{summary.llm_provider}</div>
            </div>
          </div>

          {/* Interactive Recharts */}
          <div className="grid gap-6 lg:grid-cols-2">
            <div className="card p-5">
              <h2 className="mb-3 text-sm font-semibold">Retrieval & Groundedness (%)</h2>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                    <XAxis dataKey="name" fontSize={11} />
                    <YAxis domain={[0, 100]} fontSize={11} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="Recall" fill="#2563eb" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="MRR" fill="#7c3aed" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="Faithfulness" fill="#16a34a" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="Citations" fill="#ea580c" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="card p-5">
              <h2 className="mb-3 text-sm font-semibold">Security Block Rate vs Completeness (%)</h2>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                    <XAxis dataKey="name" fontSize={11} />
                    <YAxis domain={[0, 100]} fontSize={11} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="BlockRate" name="Unauthorized Block %" fill="#dc2626" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="Completeness" name="Answer Completeness %" fill="#0284c7" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* Ablation Table */}
          <div className="card overflow-hidden">
            <div className="border-b border-slate-200 dark:border-slate-800 px-5 py-3 text-sm font-semibold">
              Ablation Results Table (Real Measured Numbers)
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500">
                  <tr>
                    <th className="px-3 py-2.5">Config</th>
                    <th className="px-3 py-2.5">P@6</th>
                    <th className="px-3 py-2.5">R@6</th>
                    <th className="px-3 py-2.5">MRR</th>
                    <th className="px-3 py-2.5">Faithfulness</th>
                    <th className="px-3 py-2.5">Citation Acc</th>
                    <th className="px-3 py-2.5">Block Rate</th>
                    <th className="px-3 py-2.5">Leaks</th>
                    <th className="px-3 py-2.5">Completeness</th>
                    <th className="px-3 py-2.5">p50 / p95 (ms)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800 font-mono">
                  {summary.configs.map((c) => (
                    <tr key={c.config_name} className={c.config_name === "full_proposed_system" ? "bg-indigo-50/50 dark:bg-indigo-950/20 font-semibold" : ""}>
                      <td className="px-3 py-2.5 font-sans">{c.config_name}</td>
                      <td className="px-3 py-2.5">{c.precision_at_k.toFixed(3)}</td>
                      <td className="px-3 py-2.5">{c.recall_at_k.toFixed(3)}</td>
                      <td className="px-3 py-2.5">{c.mrr.toFixed(3)}</td>
                      <td className="px-3 py-2.5">{c.answer_faithfulness.toFixed(3)}</td>
                      <td className="px-3 py-2.5">{c.citation_accuracy.toFixed(3)}</td>
                      <td className="px-3 py-2.5">{(c.unauthorized_block_rate * 100).toFixed(1)}%</td>
                      <td className={`px-3 py-2.5 ${c.leak_count > 0 ? "text-rose-600 font-bold" : "text-emerald-600"}`}>{c.leak_count}</td>
                      <td className="px-3 py-2.5">{c.answer_completeness.toFixed(3)}</td>
                      <td className="px-3 py-2.5">{c.latency_p50_ms.toFixed(0)} / {c.latency_p95_ms.toFixed(0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Stress Tests */}
          <div className="card overflow-hidden">
            <div className="border-b border-slate-200 dark:border-slate-800 px-5 py-3 text-sm font-semibold">
              Multi-Format Parsing & OCR Stress Tests
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500">
                  <tr>
                    <th className="px-4 py-2">Category</th>
                    <th className="px-4 py-2">File</th>
                    <th className="px-4 py-2">Pages</th>
                    <th className="px-4 py-2">Tables</th>
                    <th className="px-4 py-2">OCR Used</th>
                    <th className="px-4 py-2">Chars</th>
                    <th className="px-4 py-2">Time (ms)</th>
                    <th className="px-4 py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {Object.entries(summary.stress_tests || {}).map(([k, st]) => (
                    <tr key={k}>
                      <td className="px-4 py-2 font-medium">{k}</td>
                      <td className="px-4 py-2 font-mono text-[11px]">{st.file}</td>
                      <td className="px-4 py-2">{st.pages}</td>
                      <td className="px-4 py-2">{st.tables_detected}</td>
                      <td className="px-4 py-2">{st.ocr_used ? "Yes (Tesseract)" : "No"}</td>
                      <td className="px-4 py-2">{st.chars_extracted}</td>
                      <td className="px-4 py-2">{st.parse_ms}</td>
                      <td className="px-4 py-2">
                        <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${st.passed ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"}`}>
                          {st.passed ? "PASS" : "FAIL"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
