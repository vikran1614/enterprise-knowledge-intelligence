import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Workflow as WorkflowIcon, Play, CheckCircle2, XCircle, ShieldAlert } from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { ApprovalRequest, Workflow } from "../types";
import { StatusBadge } from "../components/Badges";

export function WorkflowsPage() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const canApprove = user?.role === "Admin" || user?.role === "Manager";
  const [title, setTitle] = useState("Q1 Security & Policy Review");
  const [goal, setGoal] = useState("Compare policy changes, extract key effective dates and amounts, and draft an executive report.");

  const { data: workflows = [] } = useQuery({
    queryKey: ["workflows"],
    queryFn: () => apiFetch<Workflow[]>("/workflows"),
  });

  const { data: inbox = [] } = useQuery({
    queryKey: ["approval-inbox"],
    queryFn: () => apiFetch<ApprovalRequest[]>("/workflows/approvals/inbox?status_filter=Pending"),
    enabled: canApprove,
  });

  const startMut = useMutation({
    mutationFn: () => apiFetch<Workflow>("/workflows", { method: "POST", body: JSON.stringify({ title, goal }) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["workflows"] });
      qc.invalidateQueries({ queryKey: ["approval-inbox"] });
    },
  });

  const decideMut = useMutation({
    mutationFn: ({ id, decision, comment }: { id: string; decision: "Approved" | "Rejected"; comment: string }) =>
      apiFetch(`/workflows/approvals/${id}/decide`, { method: "POST", body: JSON.stringify({ decision, comment }) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["workflows"] });
      qc.invalidateQueries({ queryKey: ["approval-inbox"] });
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
          <WorkflowIcon className="h-6 w-6 text-indigo-600" /> AI Agent Workflows & Approval Gates
        </h1>
        <p className="text-sm text-slate-500">
          Multi-step tool-calling plans pause automatically on high-impact steps (e.g., publishing reports) until a Manager or Admin approves.
        </p>
      </div>

      {/* Launch Form */}
      <div className="card p-5 space-y-3">
        <h2 className="text-sm font-semibold">Launch New Agent Workflow</h2>
        <div className="grid gap-3 md:grid-cols-3">
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Workflow title" className="input-field" />
          <input value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="Describe goal..." className="input-field md:col-span-2" />
        </div>
        <button onClick={() => startMut.mutate()} disabled={startMut.isPending || !goal.trim()} className="btn-primary">
          <Play className="h-4 w-4" /> {startMut.isPending ? "Running plan..." : "Run Agent Workflow"}
        </button>
      </div>

      {/* Human Approval Inbox */}
      {canApprove && (
        <div className="card p-5 space-y-3 border-amber-300 dark:border-amber-800">
          <h2 className="text-sm font-semibold flex items-center gap-2 text-amber-700 dark:text-amber-400">
            <ShieldAlert className="h-4 w-4" /> Pending Human Approval Inbox ({inbox.length})
          </h2>
          {inbox.length === 0 ? (
            <p className="text-xs text-slate-500">No high-impact workflow steps awaiting approval.</p>
          ) : (
            <div className="space-y-3">
              {inbox.map((req) => (
                <div key={req.id} className="rounded-xl border border-amber-200 dark:border-amber-900 bg-amber-50/50 dark:bg-amber-950/20 p-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-sm font-semibold">{req.action_summary}</div>
                    <StatusBadge status={req.status} />
                  </div>
                  <div className="text-xs text-slate-600 dark:text-slate-400">
                    Tool: <code className="font-mono font-semibold">{String(req.payload_preview.tool_name || "")}</code> ·
                    Sources cited: {String(req.payload_preview.source_count ?? 0)}
                  </div>
                  <div className="flex gap-2 pt-1">
                    <button
                      onClick={() => decideMut.mutate({ id: req.id, decision: "Approved", comment: "Approved via dashboard inbox." })}
                      className="btn-primary !bg-emerald-600 hover:!bg-emerald-700 !py-1.5 text-xs"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Approve & Resume
                    </button>
                    <button
                      onClick={() => decideMut.mutate({ id: req.id, decision: "Rejected", comment: "Rejected by reviewer." })}
                      className="btn-secondary !py-1.5 text-xs text-rose-600"
                    >
                      <XCircle className="h-3.5 w-3.5" /> Reject
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Workflow Timeline List */}
      <div className="space-y-4">
        {workflows.map((wf) => (
          <div key={wf.id} className="card p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-bold">{wf.title}</h3>
                <p className="text-xs text-slate-500">{wf.goal}</p>
              </div>
              <StatusBadge status={wf.status} />
            </div>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {wf.steps.map((s) => (
                <div key={s.id} className="rounded-lg border border-slate-200 dark:border-slate-800 p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-indigo-600 dark:text-indigo-400">
                      #{s.step_order} {s.tool_name}
                    </span>
                    <StatusBadge status={s.status} />
                  </div>
                  <p className="text-[11px] text-slate-500">{s.description}</p>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
