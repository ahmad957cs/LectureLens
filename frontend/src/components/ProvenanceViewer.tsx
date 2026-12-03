import { useMemo, useState } from "react";
import { AlertTriangle, Clock, FileText, Hash, Search, X } from "lucide-react";
import type { DocumentSegment, Material } from "../types/api";

interface ProvenanceViewerProps {
  material: Material;
  segments: DocumentSegment[];
  loading: boolean;
  onClose: () => void;
}

function formatSeconds(sec: number): string {
  const mins = Math.floor(sec / 60);
  const rem = (sec % 60).toFixed(1).padStart(4, "0");
  return `${String(mins).padStart(2, "0")}:${rem}`;
}

export function ProvenanceViewer({
  material,
  segments,
  loading,
  onClose,
}: ProvenanceViewerProps) {
  const [filter, setFilter] = useState("");

  const filteredSegments = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return segments;
    return segments.filter(
      (seg) =>
        seg.raw_text.toLowerCase().includes(q) ||
        (seg.section_path ?? "").toLowerCase().includes(q)
    );
  }, [segments, filter]);

  const warnings = material.metadata.warnings ?? [];

  return (
    <section
      aria-label="Source Provenance Viewer"
      className="rounded-xl border border-slate-200 bg-white shadow-sm"
    >
      <div className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <FileText className="h-4 w-4 text-brand-600" />
            <h3 className="text-sm font-semibold text-slate-900">
              Provenance Segments — {material.filename}
            </h3>
            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] uppercase text-slate-700">
              {material.modality}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            SHA-256: <span className="font-mono">{material.file_sha256.slice(0, 16)}...</span> •{" "}
            {segments.length} extracted segments
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close provenance viewer"
          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {warnings.length > 0 && (
        <div className="border-b border-amber-200 bg-amber-50 px-5 py-3 text-xs text-amber-900">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <ul className="space-y-1">
              {warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          </div>
        </div>
      )}

      <div className="border-b border-slate-100 px-5 py-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter extracted segments by text or section..."
            className="w-full rounded-lg border border-slate-200 py-1.5 pl-9 pr-3 text-xs focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500"
          />
        </div>
      </div>

      <div className="max-h-[440px] divide-y divide-slate-100 overflow-y-auto">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">
            Loading extracted segments...
          </div>
        ) : filteredSegments.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No matching segments found.
          </div>
        ) : (
          filteredSegments.map((seg) => (
            <article key={seg.id} className="space-y-2 px-5 py-3.5">
              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                <span className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 font-mono font-medium text-slate-700">
                  <Hash className="h-3 w-3" />
                  {seg.segment_index + 1}
                </span>
                {seg.page_number !== null && (
                  <span className="rounded bg-indigo-50 px-2 py-0.5 font-medium text-indigo-700">
                    Page {seg.page_number}
                  </span>
                )}
                {seg.section_path && (
                  <span className="rounded bg-sky-50 px-2 py-0.5 font-medium text-sky-700">
                    § {seg.section_path}
                  </span>
                )}
                {seg.paragraph_index !== null && (
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                    ¶ {seg.paragraph_index + 1}
                  </span>
                )}
                {seg.start_time_sec !== null && seg.end_time_sec !== null && (
                  <span className="inline-flex items-center gap-1 rounded bg-violet-50 px-2 py-0.5 font-mono font-medium text-violet-700">
                    <Clock className="h-3 w-3" />
                    {formatSeconds(seg.start_time_sec)} – {formatSeconds(seg.end_time_sec)}
                  </span>
                )}
                <span className="rounded border border-slate-200 px-2 py-0.5 font-mono text-slate-600">
                  {seg.extraction_method}
                </span>
                {seg.confidence !== null && (
                  <span className="rounded bg-emerald-50 px-2 py-0.5 text-emerald-700">
                    {Math.round(seg.confidence * 100)}% conf
                  </span>
                )}
                {seg.needs_ocr && (
                  <span className="rounded bg-amber-100 px-2 py-0.5 font-semibold text-amber-800">
                    Needs OCR (unavailable)
                  </span>
                )}
              </div>

              {seg.raw_text ? (
                <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800">
                  {seg.raw_text}
                </p>
              ) : (
                <p className="text-xs italic text-amber-700">
                  No digital text present on this page; Tesseract OCR was unavailable or disabled.
                </p>
              )}
            </article>
          ))
        )}
      </div>
    </section>
  );
}
