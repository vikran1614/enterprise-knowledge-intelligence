import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, Search, Trash2, RefreshCw, ScanText } from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { DocumentItem } from "../types";
import { SensitivityBadge, StatusBadge } from "../components/Badges";
import { PdfViewerModal } from "../components/PdfViewerModal";

export function DocumentsPage() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [department, setDepartment] = useState("");
  const [sensitivity, setSensitivity] = useState("");
  const [viewerDoc, setViewerDoc] = useState<DocumentItem | null>(null);

  const params = new URLSearchParams();
  if (search) params.set("search", search);
  if (department) params.set("department", department);
  if (sensitivity) params.set("sensitivity", sensitivity);

  const { data: docs = [], isLoading } = useQuery({
    queryKey: ["documents", search, department, sensitivity],
    queryFn: () => apiFetch<DocumentItem[]>(`/documents?${params.toString()}`),
    refetchInterval: 8000,
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/documents/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["documents"] }),
  });

  const reindexMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/documents/${id}/reindex`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["documents"] }),
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Document Library</h1>
        <p className="text-sm text-slate-500">
          Showing only documents authorized for role <strong>{user?.role}</strong> ({user?.department}).
        </p>
      </div>

      <div className="card p-4 grid gap-3 sm:grid-cols-4">
        <div className="relative sm:col-span-2">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            placeholder="Search title or filename..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="input-field pl-9"
          />
        </div>
        <select value={department} onChange={(e) => setDepartment(e.target.value)} className="input-field">
          <option value="">All Departments</option>
          {["HR", "Finance", "Legal", "Engineering", "General"].map((d) => (
            <option key={d} value={d}>{d}</option>
          ))}
        </select>
        <select value={sensitivity} onChange={(e) => setSensitivity(e.target.value)} className="input-field">
          <option value="">All Sensitivities</option>
          {["Public", "Internal", "Confidential", "Restricted"].map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
      </div>

      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800/50 text-slate-500">
              <tr>
                <th className="px-4 py-3">Document</th>
                <th className="px-4 py-3">Format</th>
                <th className="px-4 py-3">Department</th>
                <th className="px-4 py-3">Sensitivity</th>
                <th className="px-4 py-3">Allowed Roles</th>
                <th className="px-4 py-3">Version</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Chunks</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {isLoading ? (
                <tr><td colSpan={9} className="px-4 py-8 text-center text-slate-400">Loading documents...</td></tr>
              ) : docs.length === 0 ? (
                <tr><td colSpan={9} className="px-4 py-8 text-center text-slate-400">No matching documents accessible.</td></tr>
              ) : (
                docs.map((doc) => (
                  <tr key={doc.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                    <td className="px-4 py-3">
                      <div className="font-semibold flex items-center gap-1.5">
                        {doc.title}
                        {doc.ocr_used && (
                          <span title="OCR extracted" className="inline-flex items-center gap-0.5 rounded bg-purple-100 dark:bg-purple-950/60 px-1.5 py-0.5 text-[10px] text-purple-700 dark:text-purple-300">
                            <ScanText className="h-3 w-3" /> OCR
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-500">{doc.filename}</div>
                    </td>
                    <td className="px-4 py-3 uppercase font-mono text-[11px]">{doc.file_type}</td>
                    <td className="px-4 py-3">{doc.department}</td>
                    <td className="px-4 py-3"><SensitivityBadge level={doc.sensitivity} /></td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {doc.allowed_roles.map((r) => (
                          <span key={r} className="rounded bg-slate-100 dark:bg-slate-800 px-1.5 py-0.5 text-[10px]">{r}</span>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3">v{doc.current_version}</td>
                    <td className="px-4 py-3"><StatusBadge status={doc.status} /></td>
                    <td className="px-4 py-3">{doc.chunk_count} ({doc.page_count}p)</td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1">
                        <button onClick={() => setViewerDoc(doc)} className="rounded p-1.5 hover:bg-slate-200 dark:hover:bg-slate-700" title="View document">
                          <Eye className="h-3.5 w-3.5" />
                        </button>
                        {(user?.role === "Admin" || user?.role === "Manager" || doc.owner_id === user?.id) && (
                          <button onClick={() => reindexMut.mutate(doc.id)} className="rounded p-1.5 hover:bg-slate-200 dark:hover:bg-slate-700" title="Reindex">
                            <RefreshCw className="h-3.5 w-3.5" />
                          </button>
                        )}
                        {(user?.role === "Admin" || doc.owner_id === user?.id) && (
                          <button
                            onClick={() => {
                              if (confirm(`Delete '${doc.title}'?`)) deleteMut.mutate(doc.id);
                            }}
                            className="rounded p-1.5 text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40"
                            title="Delete"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {viewerDoc && (
        <PdfViewerModal
          documentId={viewerDoc.id}
          docTitle={viewerDoc.title}
          initialPage={1}
          onClose={() => setViewerDoc(null)}
        />
      )}
    </div>
  );
}
