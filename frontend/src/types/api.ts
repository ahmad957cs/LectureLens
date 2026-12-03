export interface ApiResponse<T> {
  data: T;
  meta?: Record<string, unknown>;
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
}

export interface Lecture {
  id: number;
  course_id: number;
  title: string;
  order_index: number;
  description: string | null;
  material_count: number;
  created_at: string | null;
}

export interface Course {
  id: number;
  title: string;
  code: string | null;
  description: string | null;
  lecture_count: number;
  lectures?: Lecture[];
  created_at: string | null;
  updated_at: string | null;
}

export type Modality = "pdf" | "docx" | "text" | "subtitle" | "audio" | "video";

export type JobStatus = "queued" | "running" | "retrying" | "completed" | "failed";

export interface IngestionJob {
  id: number;
  course_id: number;
  material_id: number | null;
  job_type: string;
  status: JobStatus;
  current_stage: string;
  progress_pct: number;
  retry_count: number;
  max_retries: number;
  log: Record<string, unknown>;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string | null;
}

export interface MaterialMetadata {
  warnings?: string[];
  page_count?: number;
  duration_sec?: number;
  ocr_unavailable_pages?: number[];
  ocr_pages?: number[];
  segment_count?: number;
  [key: string]: unknown;
}

export interface Material {
  id: number;
  lecture_id: number;
  filename: string;
  file_sha256: string;
  file_size_bytes: number;
  modality: Modality;
  mime_type: string | null;
  status: "pending" | "processing" | "ready" | "failed";
  error_message: string | null;
  metadata: MaterialMetadata;
  latest_job: IngestionJob | null;
  created_at: string | null;
}

export interface DocumentSegment {
  id: number;
  material_id: number;
  segment_index: number;
  page_number: number | null;
  section_path: string | null;
  paragraph_index: number | null;
  start_time_sec: number | null;
  end_time_sec: number | null;
  extraction_method: string;
  needs_ocr: boolean;
  confidence: number | null;
  raw_text: string;
}

export interface HealthData {
  status: string;
  service: string;
  phase: number;
  fts5_supported: boolean;
}

export interface CapabilitiesData {
  runtime: {
    os: string;
    os_release: string;
    python_version: string;
    device_mode: string;
    cuda_available: boolean;
  };
  database: {
    version: string;
    journal_mode: string;
    foreign_keys: boolean;
    fts5_supported: boolean;
  };
  python_packages: Record<string, boolean>;
  system_binaries: Record<string, boolean>;
  feature_modes: {
    ocr_mode: string;
    optional_llm: string;
    whisper_model: string;
    embed_model: string;
  };
}

export interface Learner {
  id: number;
  name: string;
  email: string | null;
  created_at: string | null;
}
