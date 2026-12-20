import { useEffect, useState } from "react";
import { X, ChevronLeft, ChevronRight, Download, FileText, Image as ImageIcon } from "lucide-react";
import { apiFetch, fetchAuthorizedBlob } from "../lib/api";

interface PageData {
  document_id: string;
  title: string;
  filename: string;
  file_type: string;
  version: number;
  page_number: number;
  page_count: number;
  has_pdf_preview: boolean;
  chunks: Array<{
    id: string;
    section_heading: string | null;
    chunk_type: string;
    content: string;
  }>;
}

interface PdfViewerModalProps {
  documentId: string;
  docTitle: string;
  initialPage: number;
  highlightSnippet?: string;
  onClose: () => void;
}

export function PdfViewerModal({
  documentId,
  docTitle,
  initialPage,
  highlightSnippet,
  onClose,
}: PdfViewerModalProps) {
  const [page, setPage] = useState(initialPage || 1);
  const [pageData, setPageData] = useState<PageData | null>(null);
  const [imgUrl, setImgUrl] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"rendered" | "text">("rendered");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let revokeUrl: string | null = null;
    setLoading(true);
    setError(null);
    setImgUrl(null);

    (async () => {
      try {
        const data = await apiFetch<PageData>(`/documents/${documentId}/pages/${page}`);
        if (!active) return;
        setPageData(data);
        if (data.has_pdf_preview) {
          const hl = highlightSnippet ? `&highlight=${encodeURIComponent(highlightSnippet.slice(0, 180))}` : "";
          const url = await fetchAuthorizedBlob(`/documents/${documentId}/pages/${page}/image?v=${data.version}${hl}`);
          if (!active) {
            URL.revokeObjectURL(url);
            return;
          }
          revokeUrl = url;
          setImgUrl(url);
          setViewMode("rendered");
        } else {
          setViewMode("text");
        }
      } catch (e) {
        if (active) setError((e as Error).message);
      } finally {
        if (active) setLoading(false);
      }
    })();

    return () => {
      active = false;
      if (revokeUrl) URL.revokeObjectURL(revokeUrl);
    };
  }, [documentId, page, highlightSnippet]);

  const handleDownload = async () => {
    const url = await fetchAuthorizedBlob(`/documents/${documentId}/file`);
    const a = document.createElement("a");
    a.href = url;
    a.download = pageData?.filename || `${docTitle}.pdf`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  };

  const snippetKey = (highlightSnippet || "").toLowerCase().slice(0, 60);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-sm">
      <div className="flex h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-2xl">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 px-5 py-3">
          <div>
            <h3 className="text-base font-semibold">{docTitle}</h3>
            <p className="text-xs text-slate-500">
              Page {page} {pageData ? `of ${pageData.page_count} · v${pageData.version} · ${pageData.file_type.toUpperCase()}` : ""}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {pageData?.has_pdf_preview && (
              <div className="flex rounded-lg border border-slate-200 dark:border-slate-700 p-0.5 text-xs">
                <button
                  onClick={() => setViewMode("rendered")}
                  className={`flex items-center gap-1 rounded-md px-2.5 py-1 ${viewMode === "rendered" ? "bg-indigo-600 text-white" : "text-slate-600 dark:text-slate-300"}`}
                >
                  <ImageIcon className="h-3.5 w-3.5" /> Page
                </button>
                <button
                  onClick={() => setViewMode("text")}
                  className={`flex items-center gap-1 rounded-md px-2.5 py-1 ${viewMode === "text" ? "bg-indigo-600 text-white" : "text-slate-600 dark:text-slate-300"}`}
                >
                  <FileText className="h-3.5 w-3.5" /> Text
                </button>
              </div>
            )}
            <button onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page <= 1} className="btn-secondary !px-2 !py-1.5">
              <ChevronLeft className="h-4 w-4" />
            </button>
            <button
              onClick={() => setPage((p) => Math.min(pageData?.page_count || p + 1, p + 1))}
              disabled={pageData != null && page >= pageData.page_count}
              className="btn-secondary !px-2 !py-1.5"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
            <button onClick={handleDownload} className="btn-secondary !px-2.5 !py-1.5 text-xs">
              <Download className="h-3.5 w-3.5" /> Download
            </button>
            <button onClick={onClose} className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800">
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Highlighted Evidence Banner */}
        {highlightSnippet && (
          <div className="border-b border-amber-200 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/30 px-5 py-2 text-xs text-amber-900 dark:text-amber-200">
            <span className="font-semibold">Cited Evidence: </span>
            {highlightSnippet.slice(0, 260)}
          </div>
        )}

        {/* Body */}
        <div className="flex-1 overflow-auto bg-slate-100 dark:bg-slate-950 p-4">
          {loading ? (
            <div className="flex h-full items-center justify-center text-sm text-slate-500">Loading page {page}...</div>
          ) : error ? (
            <div className="rounded-lg bg-rose-50 dark:bg-rose-950/40 p-4 text-sm text-rose-700 dark:text-rose-300">{error}</div>
          ) : viewMode === "rendered" && imgUrl ? (
            <div className="flex justify-center">
              <img src={imgUrl} alt={`${docTitle} page ${page}`} className="max-w-full rounded-lg border border-slate-300 dark:border-slate-700 shadow-lg bg-white" />
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-3">
              {pageData?.chunks.length ? (
                pageData.chunks.map((c) => {
                  const isHit = snippetKey && c.content.toLowerCase().includes(snippetKey.slice(0, 32));
                  return (
                    <div
                      key={c.id}
                      className={`rounded-xl border p-4 text-sm whitespace-pre-wrap leading-relaxed ${
                        isHit
                          ? "border-amber-400 bg-amber-50 dark:bg-amber-950/30 ring-2 ring-amber-400/30"
                          : "border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900"
                      }`}
                    >
                      <div className="mb-1.5 flex items-center justify-between text-xs text-slate-500">
                        <span className="font-medium">{c.section_heading || "Body"}</span>
                        <span className="uppercase">{c.chunk_type}</span>
                      </div>
                      {c.content}
                    </div>
                  );
                })
              ) : (
                <p className="text-center text-sm text-slate-500">No indexed chunks on this page.</p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
