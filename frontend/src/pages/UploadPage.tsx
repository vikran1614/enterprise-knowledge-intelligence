import React, { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { UploadCloud, FileText, CheckCircle2, AlertCircle, X } from "lucide-react";
import { API_BASE, tokenStore } from "../lib/api";
import type { Department, Role, Sensitivity } from "../types";

interface UploadResultItem {
  version: number;
  duplicate: boolean;
  is_new_version: boolean;
  message: string;
  document: { id: string; title: string; status: string };
}

export function UploadPage() {
  const qc = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [department, setDepartment] = useState<Department>("Engineering");
  const [sensitivity, setSensitivity] = useState<Sensitivity>("Internal");
  const [allowedRoles, setAllowedRoles] = useState<Role[]>(["Admin", "Manager", "Employee"]);
  const [dragOver, setDragOver] = useState(false);
  const [progress, setProgress] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [results, setResults] = useState<UploadResultItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  const toggleRole = (r: Role) => {
    if (r === "Admin") return;
    setAllowedRoles((prev) => (prev.includes(r) ? prev.filter((x) => x !== r) : [...prev, r]));
  };

  const addFiles = (list: FileList | null) => {
    if (!list) return;
    setFiles((prev) => [...prev, ...Array.from(list)]);
  };

  const handleUpload = async () => {
    if (!files.length) return;
    setUploading(true);
    setError(null);
    setProgress(15);

    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    form.append("department", department);
    form.append("sensitivity", sensitivity);
    form.append("allowed_roles", allowedRoles.join(","));

    try {
      const xhr = new XMLHttpRequest();
      const response = await new Promise<UploadResultItem[]>((resolve, reject) => {
        xhr.open("POST", `${API_BASE}/documents/upload`);
        const tok = tokenStore.getAccess();
        if (tok) xhr.setRequestHeader("Authorization", `Bearer ${tok}`);
        xhr.upload.onprogress = (ev) => {
          if (ev.lengthComputable) setProgress(Math.round((ev.loaded / ev.total) * 100));
        };
        xhr.onload = () => {
          if (xhr.status >= 200 && xhr.status < 300) {
            resolve(JSON.parse(xhr.responseText));
          } else {
            try {
              const err = JSON.parse(xhr.responseText);
              reject(new Error(err.detail || `Upload failed (${xhr.status})`));
            } catch {
              reject(new Error(`Upload failed (${xhr.status})`));
            }
          }
        };
        xhr.onerror = () => reject(new Error("Network error during upload."));
        xhr.send(form);
      });
      setResults(response);
      setFiles([]);
      setProgress(100);
      qc.invalidateQueries({ queryKey: ["documents"] });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Upload & Ingest Documents</h1>
        <p className="text-sm text-slate-500">
          Supported formats: PDF (with OCR fallback), DOCX, PPTX, CSV, TXT · Max 25 MB · SHA-256 deduplication & auto-versioning.
        </p>
      </div>

      {/* Dropzone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          addFiles(e.dataTransfer.files);
        }}
        onClick={() => inputRef.current?.click()}
        className={`card cursor-pointer border-2 border-dashed p-10 text-center transition ${
          dragOver ? "border-indigo-500 bg-indigo-50 dark:bg-indigo-950/30" : "border-slate-300 dark:border-slate-700 hover:border-indigo-400"
        }`}
      >
        <UploadCloud className="mx-auto h-10 w-10 text-indigo-600 mb-3" />
        <div className="text-sm font-semibold">Drag & drop files here, or click to browse</div>
        <div className="mt-1 text-xs text-slate-500">Multi-file batch upload supported with background indexing</div>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf,.docx,.pptx,.csv,.txt"
          className="hidden"
          onChange={(e) => addFiles(e.target.files)}
        />
      </div>

      {/* RBAC Metadata */}
      <div className="card p-5 space-y-4">
        <h2 className="text-sm font-semibold">Access Control & Classification</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-medium">Department</label>
            <select className="input-field" value={department} onChange={(e) => setDepartment(e.target.value as Department)}>
              {["HR", "Finance", "Legal", "Engineering", "General"].map((d) => (
                <option key={d} value={d}>{d}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Sensitivity Level</label>
            <select className="input-field" value={sensitivity} onChange={(e) => setSensitivity(e.target.value as Sensitivity)}>
              {["Public", "Internal", "Confidential", "Restricted"].map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>
        </div>
        <div>
          <label className="mb-2 block text-xs font-medium">Allowed Roles (Admin always included)</label>
          <div className="flex flex-wrap gap-2">
            {(["Admin", "Manager", "Employee", "Guest"] as Role[]).map((r) => {
              const checked = allowedRoles.includes(r);
              return (
                <button
                  key={r}
                  type="button"
                  onClick={() => toggleRole(r)}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                    checked
                      ? "border-indigo-600 bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                      : "border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-400"
                  }`}
                >
                  {r}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Selected Files */}
      {files.length > 0 && (
        <div className="card p-4 space-y-2">
          <div className="text-xs font-semibold">{files.length} file(s) ready</div>
          {files.map((f, i) => (
            <div key={`${f.name}-${i}`} className="flex items-center justify-between rounded-lg bg-slate-50 dark:bg-slate-800/60 px-3 py-2 text-xs">
              <div className="flex items-center gap-2 truncate">
                <FileText className="h-4 w-4 text-indigo-600 shrink-0" />
                <span className="truncate font-medium">{f.name}</span>
                <span className="text-slate-400">({(f.size / 1024).toFixed(1)} KB)</span>
              </div>
              <button onClick={() => setFiles((prev) => prev.filter((_, idx) => idx !== i))} className="text-slate-400 hover:text-rose-600">
                <X className="h-4 w-4" />
              </button>
            </div>
          ))}
          {uploading && (
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
              <div className="h-full bg-indigo-600 transition-all" style={{ width: `${progress}%` }} />
            </div>
          )}
          <button onClick={handleUpload} disabled={uploading} className="btn-primary mt-2">
            {uploading ? `Uploading (${progress}%)...` : "Upload & Queue Indexing"}
          </button>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 dark:bg-rose-950/40 p-4 text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0" /> {error}
        </div>
      )}

      {results.length > 0 && (
        <div className="card p-4 space-y-2">
          <div className="text-xs font-semibold">Upload Results</div>
          {results.map((r, i) => (
            <div key={i} className="flex items-center gap-2 rounded-lg bg-emerald-50 dark:bg-emerald-950/30 p-3 text-xs text-emerald-800 dark:text-emerald-300">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>{r.message}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
