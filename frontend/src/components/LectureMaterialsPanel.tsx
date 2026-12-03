import { ChangeEvent, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  Loader2,
  RefreshCw,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { api } from "../api/client";
import type { DocumentSegment, Lecture, Material } from "../types/api";
import { ProvenanceViewer } from "./ProvenanceViewer";

interface LectureMaterialsPanelProps {
  lecture: Lecture;
  onMaterialsChanged?: () => void;
}

const ACCEPTED_EXTENSIONS =
  ".pdf,.docx,.txt,.md,.srt,.vtt,.mp3,.wav,.m4a,.mp4,.mkv,.webm";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function LectureMaterialsPanel({
  lecture,
  onMaterialsChanged,
}: LectureMaterialsPanelProps) {
  const [materials, setMaterials] = useState<Material[]>([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedMaterial, setSelectedMaterial] = useState<Material | null>(null);
  const [segments, setSegments] = useState<DocumentSegment[]>([]);
  const [segmentsLoading, setSegmentsLoading] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  async function refreshMaterials() {
    try {
      const data = await api.listMaterials(lecture.id);
      setMaterials(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load materials.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setLoading(true);
    setSelectedMaterial(null);
    setSegments([]);
    void refreshMaterials();
  }, [lecture.id]);

  // Poll active background jobs automatically while any material is pending/processing
  useEffect(() => {
    const hasActiveJobs = materials.some((m) => {
      const jobStatus = m.latest_job?.status;
      return (
        m.status === "pending" ||
        m.status === "processing" ||
        jobStatus === "queued" ||
        jobStatus === "running" ||
        jobStatus === "retrying"
      );
    });
    if (!hasActiveJobs) return;

    const timer = window.setInterval(() => {
      void refreshMaterials();
    }, 800);
    return () => window.clearInterval(timer);
  }, [materials, lecture.id]);

  async function handleFileSelect(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      setUploading(true);
      setError(null);
      const result = await api.uploadMaterial(lecture.id, file);
      setMaterials((prev) => [result.material, ...prev]);
      onMaterialsChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  }

  async function handleInspectSegments(material: Material) {
    setSelectedMaterial(material);
    setSegmentsLoading(true);
    try {
      const data = await api.listMaterialSegments(material.id);
      setSegments(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load extracted segments.");
    } finally {
      setSegmentsLoading(false);
    }
  }

  async function handleRetryJob(jobId: number) {
    try {
      setError(null);
      await api.retryJob(jobId);
      await refreshMaterials();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to retry ingestion job.");
    }
  }

  async function handleDeleteMaterial(materialId: number) {
    try {
      setError(null);
      await api.deleteMaterial(materialId);
      setMaterials((prev) => prev.filter((m) => m.id !== materialId));
      if (selectedMaterial?.id === materialId) {
        setSelectedMaterial(null);
        setSegments([]);
      }
      onMaterialsChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete material.");
    }
  }

  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Upload Lecture Materials — {lecture.title}
            </h3>
            <p className="mt-0.5 text-xs text-slate-500">
              Supported: PDF, DOCX, TXT/MD, SRT/VTT subtitles, and MP3/WAV/M4A/MP4/MKV/WEBM audio
              or video.
            </p>
          </div>
          <div>
            <input
              ref={fileInputRef}
              id={`material-upload-${lecture.id}`}
              type="file"
              accept={ACCEPTED_EXTENSIONS}
              onChange={(e) => void handleFileSelect(e)}
              disabled={uploading}
              className="hidden"
            />
            <label
              htmlFor={`material-upload-${lecture.id}`}
              className={`inline-flex cursor-pointer items-center gap-2 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-700 ${
                uploading ? "pointer-events-none opacity-60" : ""
              }`}
            >
              {uploading ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <UploadCloud className="h-4 w-4" />
              )}
              {uploading ? "Uploading..." : "Upload File"}
            </label>
          </div>
        </div>
      </section>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h3 className="text-sm font-semibold text-slate-900">
            Ingested Materials ({materials.length})
          </h3>
        </div>

        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading materials...</div>
        ) : materials.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No files uploaded to this lecture yet.
          </div>
        ) : (
          <ul className="divide-y divide-slate-100">
            {materials.map((mat) => {
              const job = mat.latest_job;
              const isRunning =
                mat.status === "pending" ||
                mat.status === "processing" ||
                job?.status === "queued" ||
                job?.status === "running" ||
                job?.status === "retrying";

              return (
                <li key={mat.id} className="space-y-2.5 px-5 py-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-sm font-semibold text-slate-900">
                          {mat.filename}
                        </span>
                        <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] uppercase text-slate-700">
                          {mat.modality}
                        </span>
                        <span className="text-xs text-slate-500">
                          {formatBytes(mat.file_size_bytes)}
                        </span>
                      </div>
                      <p className="mt-0.5 font-mono text-[11px] text-slate-400">
                        sha256:{mat.file_sha256.slice(0, 12)}
                        {mat.metadata.segment_count !== undefined &&
                          ` • ${mat.metadata.segment_count} segments`}
                      </p>
                    </div>

                    <div className="flex items-center gap-2">
                      {mat.status === "ready" && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Ready
                        </span>
                      )}
                      {isRunning && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-brand-50 px-2.5 py-0.5 text-xs font-medium text-brand-700">
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          {job?.status === "retrying"
                            ? `Retrying (${job.retry_count}/${job.max_retries})`
                            : job?.current_stage ?? "Processing"}
                        </span>
                      )}
                      {mat.status === "failed" && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-medium text-rose-700">
                          <AlertCircle className="h-3.5 w-3.5" />
                          Failed
                        </span>
                      )}

                      {mat.status === "ready" && (
                        <button
                          type="button"
                          onClick={() => void handleInspectSegments(mat)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <Eye className="h-3.5 w-3.5" />
                          Inspect Provenance
                        </button>
                      )}

                      {mat.status === "failed" && job && (
                        <button
                          type="button"
                          onClick={() => void handleRetryJob(job.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          Retry
                        </button>
                      )}

                      <button
                        type="button"
                        aria-label={`Delete ${mat.filename}`}
                        onClick={() => void handleDeleteMaterial(mat.id)}
                        className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>

                  {isRunning && job && (
                    <div className="space-y-1">
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                        <div
                          className="h-full bg-brand-600 transition-all"
                          style={{ width: `${Math.max(10, job.progress_pct)}%` }}
                        />
                      </div>
                    </div>
                  )}

                  {mat.error_message && (
                    <p className="rounded bg-rose-50 px-3 py-2 text-xs text-rose-800">
                      {mat.error_message}
                    </p>
                  )}

                  {(mat.metadata.warnings?.length ?? 0) > 0 && (
                    <p className="rounded bg-amber-50 px-3 py-2 text-xs text-amber-800">
                      {mat.metadata.warnings?.join(" ")}
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {selectedMaterial && (
        <ProvenanceViewer
          material={selectedMaterial}
          segments={segments}
          loading={segmentsLoading}
          onClose={() => {
            setSelectedMaterial(null);
            setSegments([]);
          }}
        />
      )}
    </div>
  );
}
