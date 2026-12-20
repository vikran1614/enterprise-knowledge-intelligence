import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck, Users, Activity } from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { AuditLog, Department, Role, User } from "../types";

export function AdminPage() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const [tab, setTab] = useState<"audit" | "users">(user?.role === "Admin" ? "users" : "audit");

  const { data: users = [] } = useQuery({
    queryKey: ["admin-users"],
    queryFn: () => apiFetch<User[]>("/admin/users"),
    enabled: user?.role === "Admin",
  });

  const { data: logs = [] } = useQuery({
    queryKey: ["audit-logs"],
    queryFn: () => apiFetch<AuditLog[]>("/audit/logs?limit=120"),
  });

  const updateUserMut = useMutation({
    mutationFn: ({ id, role, department }: { id: string; role: Role; department: Department }) =>
      apiFetch(`/admin/users/${id}`, { method: "PATCH", body: JSON.stringify({ role, department }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-users"] }),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <ShieldCheck className="h-6 w-6 text-indigo-600" /> Admin & Audit Trail
          </h1>
          <p className="text-sm text-slate-500">Manage user roles, department access, and inspect full query/security audit logs.</p>
        </div>
        <div className="flex rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-1 text-xs">
          {user?.role === "Admin" && (
            <button onClick={() => setTab("users")} className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 ${tab === "users" ? "bg-indigo-600 text-white" : ""}`}>
              <Users className="h-3.5 w-3.5" /> Users & Roles
            </button>
          )}
          <button onClick={() => setTab("audit")} className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 ${tab === "audit" ? "bg-indigo-600 text-white" : ""}`}>
            <Activity className="h-3.5 w-3.5" /> Audit Logs ({logs.length})
          </button>
        </div>
      </div>

      {tab === "users" && user?.role === "Admin" && (
        <div className="card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500">
                <tr>
                  <th className="px-4 py-3">User</th>
                  <th className="px-4 py-3">Email</th>
                  <th className="px-4 py-3">Role</th>
                  <th className="px-4 py-3">Department</th>
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="px-4 py-3 font-medium">{u.full_name}</td>
                    <td className="px-4 py-3 text-slate-500">{u.email}</td>
                    <td className="px-4 py-3">
                      <select
                        value={u.role}
                        onChange={(e) => updateUserMut.mutate({ id: u.id, role: e.target.value as Role, department: u.department })}
                        className="rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-2 py-1 text-xs"
                      >
                        {["Admin", "Manager", "Employee", "Guest"].map((r) => (
                          <option key={r} value={r}>{r}</option>
                        ))}
                      </select>
                    </td>
                    <td className="px-4 py-3">
                      <select
                        value={u.department}
                        onChange={(e) => updateUserMut.mutate({ id: u.id, role: u.role, department: e.target.value as Department })}
                        className="rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-2 py-1 text-xs"
                      >
                        {["HR", "Finance", "Legal", "Engineering", "General"].map((d) => (
                          <option key={d} value={d}>{d}</option>
                        ))}
                      </select>
                    </td>
                    <td className="px-4 py-3">
                      <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${u.is_active ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"}`}>
                        {u.is_active ? "Active" : "Disabled"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "audit" && (
        <div className="card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500">
                <tr>
                  <th className="px-3 py-2.5">Time</th>
                  <th className="px-3 py-2.5">User (Role)</th>
                  <th className="px-3 py-2.5">Action</th>
                  <th className="px-3 py-2.5">Query / Resource</th>
                  <th className="px-3 py-2.5">Mode</th>
                  <th className="px-3 py-2.5">Blocked</th>
                  <th className="px-3 py-2.5">Latency</th>
                  <th className="px-3 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {logs.map((l) => (
                  <tr key={l.id} className={l.status === "flagged" ? "bg-rose-50/50 dark:bg-rose-950/20" : ""}>
                    <td className="px-3 py-2 whitespace-nowrap text-[11px] text-slate-500">
                      {new Date(l.created_at).toLocaleTimeString()}
                    </td>
                    <td className="px-3 py-2">{l.user_email || "system"} <span className="text-slate-400">({l.user_role || "—"})</span></td>
                    <td className="px-3 py-2 font-mono text-[11px]">{l.action}</td>
                    <td className="px-3 py-2 max-w-xs truncate">{l.query_text || l.resource_id || "—"}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{l.retrieval_mode || "—"}</td>
                    <td className="px-3 py-2">{l.blocked_count}</td>
                    <td className="px-3 py-2">{l.latency_ms ? `${Math.round(l.latency_ms)}ms` : "—"}</td>
                    <td className="px-3 py-2">
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        l.status === "flagged" ? "bg-rose-100 text-rose-800" : l.status === "error" ? "bg-amber-100 text-amber-800" : "bg-emerald-100 text-emerald-800"
                      }`}>
                        {l.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
