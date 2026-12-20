import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { FileText, MessageSquare, ShieldAlert, Upload, Workflow, BarChart3, CheckCircle2 } from "lucide-react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { DocumentItem } from "../types";
import { SensitivityBadge, StatusBadge } from "../components/Badges";

export function DashboardPage() {
  const { user } = useAuth();
  const { data: docs = [] } = useQuery({
    queryKey: ["documents"],
    queryFn: () => apiFetch<DocumentItem[]>("/documents"),
  });
  const { data: auditSummary } = useQuery({
    queryKey: ["audit-summary"],
    queryFn: () =>
      apiFetch<{
        total_queries: number;
        total_blocked_chunks: number;
        injection_flags: number;
        avg_query_latency_ms: number;
      }>("/audit/summary"),
    enabled: user?.role === "Admin" || user?.role === "Manager",
  });

  const deptCounts = docs.reduce<Record<string, number>>((acc, d) => {
    acc[d.department] = (acc[d.department] || 0) + 1;
    return acc;
  }, {});
  const chartData = Object.entries(deptCounts).map(([dept, count]) => ({ dept, count }));
  const totalChunks = docs.reduce((s, d) => s + d.chunk_count, 0);
  const indexedCount = docs.filter((d) => d.status === "Indexed").length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Welcome back, {user?.full_name.split(" ")[0]}</h1>
          <p className="text-sm text-slate-500">
            Active Role: <span className="font-semibold text-indigo-600 dark:text-indigo-400">{user?.role}</span> · Department:{" "}
            <span className="font-medium">{user?.department}</span> · Pre-retrieval RBAC active
          </p>
        </div>
        <div className="flex gap-2">
          <Link to="/upload" className="btn-secondary">
            <Upload className="h-4 w-4" /> Upload Docs
          </Link>
          <Link to="/chat" className="btn-primary">
            <MessageSquare className="h-4 w-4" /> Ask Knowledge Base
          </Link>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="card p-4">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Authorized Documents</span>
            <FileText className="h-4 w-4 text-indigo-600" />
          </div>
          <div className="mt-2 text-2xl font-bold">{docs.length}</div>
          <div className="mt-1 text-xs text-emerald-600">{indexedCount} indexed & searchable</div>
        </div>
        <div className="card p-4">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Semantic Chunks Visible</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          </div>
          <div className="mt-2 text-2xl font-bold">{totalChunks}</div>
          <div className="mt-1 text-xs text-slate-500">pgvector HNSW + tsvector GIN</div>
        </div>
        <div className="card p-4">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>RBAC Blocked Chunks</span>
            <ShieldAlert className="h-4 w-4 text-amber-600" />
          </div>
          <div className="mt-2 text-2xl font-bold">{auditSummary?.total_blocked_chunks ?? "—"}</div>
          <div className="mt-1 text-xs text-slate-500">
            {auditSummary ? `${auditSummary.injection_flags} prompt-injection flags` : "Admin/Manager metric"}
          </div>
        </div>
        <div className="card p-4">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Avg Query Latency</span>
            <BarChart3 className="h-4 w-4 text-sky-600" />
          </div>
          <div className="mt-2 text-2xl font-bold">
            {auditSummary?.avg_query_latency_ms ? `${Math.round(auditSummary.avg_query_latency_ms)} ms` : "—"}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {auditSummary ? `${auditSummary.total_queries} audited queries` : "Verified hybrid rerank"}
          </div>
        </div>
      </div>

      {/* Charts + Quick Actions */}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="card p-5 lg:col-span-2">
          <h2 className="mb-4 text-sm font-semibold">Accessible Documents by Department</h2>
          <div className="h-60">
            {chartData.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <XAxis dataKey="dept" fontSize={12} />
                  <YAxis allowDecimals={false} fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#4f46e5" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center text-sm text-slate-400">
                No accessible documents yet. Upload or run the seed script.
              </div>
            )}
          </div>
        </div>

        <div className="card p-5 space-y-3">
          <h2 className="text-sm font-semibold">Quick Workflows</h2>
          {[
            { to: "/chat", title: "Grounded RAG Chat", desc: "Hybrid + rerank with inline page citations", icon: MessageSquare },
            { to: "/compare", title: "Compare Versions", desc: "Detect added, removed & changed clauses", icon: FileText },
            { to: "/workflows", title: "Agent Approval Inbox", desc: "Review paused high-impact steps", icon: Workflow },
            { to: "/evaluation", title: "Research Benchmark", desc: "5-config ablation & leak test metrics", icon: BarChart3 },
          ].map((q) => {
            const Icon = q.icon;
            return (
              <Link
                key={q.to}
                to={q.to}
                className="flex items-start gap-3 rounded-lg border border-slate-200 dark:border-slate-800 p-3 hover:border-indigo-400 hover:bg-indigo-50/40 dark:hover:bg-indigo-950/20 transition"
              >
                <Icon className="mt-0.5 h-4 w-4 text-indigo-600 shrink-0" />
                <div>
                  <div className="text-xs font-semibold">{q.title}</div>
                  <div className="text-[11px] text-slate-500">{q.desc}</div>
                </div>
              </Link>
            );
          })}
        </div>
      </div>

      {/* Recent Docs */}
      <div className="card overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-5 py-3">
          <h2 className="text-sm font-semibold">Recent Authorized Documents</h2>
          <Link to="/documents" className="text-xs font-medium text-indigo-600 hover:underline">View all</Link>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800/50 text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Title</th>
                <th className="px-4 py-2.5">Dept</th>
                <th className="px-4 py-2.5">Sensitivity</th>
                <th className="px-4 py-2.5">Version</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Chunks</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {docs.slice(0, 8).map((d) => (
                <tr key={d.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                  <td className="px-4 py-2.5 font-medium">{d.title}</td>
                  <td className="px-4 py-2.5">{d.department}</td>
                  <td className="px-4 py-2.5"><SensitivityBadge level={d.sensitivity} /></td>
                  <td className="px-4 py-2.5">v{d.current_version}</td>
                  <td className="px-4 py-2.5"><StatusBadge status={d.status} /></td>
                  <td className="px-4 py-2.5">{d.chunk_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
