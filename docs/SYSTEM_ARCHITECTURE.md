# System Architecture — LectureLens

## 1. Architectural Overview

LectureLens uses a **local-first, modular two-tier client–server architecture** tailored for Windows 10 workstations without requiring Docker, Redis, or external cloud APIs:

```text
┌───────────────────────────────────────────────────────────────────────────┐
│                    FRONTEND (React 18 + Vite + TypeScript)                │
│  Tailwind CSS • React Router • TanStack Query (or typed fetch hooks)      │
│  • Courses & Material Uploader     • Concept Graph (@xyflow/react)        │
│  • Hybrid Semantic Search          • Diagnostic Quiz & Grading View       │
│  • Knowledge Gap Dashboard (Recharts) & Provenance Drawer                 │
└────────────────────────────────────┬──────────────────────────────────────┘
                                     │ HTTP / JSON (REST API, localhost:5000)
┌────────────────────────────────────▼──────────────────────────────────────┐
│                     BACKEND (Python 3.12 + Flask REST API)                │
│  Blueprints: /api/health, /api/courses, /api/lectures, /api/materials,    │
│              /api/jobs, /api/concepts, /api/search, /api/quizzes,         │
│              /api/gaps, /api/learners                                     │
├────────────────────────────────────┬──────────────────────────────────────┤
│  SQLite-Backed Worker Pool         │  Lazy Model Registry (Singleton)     │
│  (ThreadPoolExecutor, 1–2 workers) │  • spaCy (en_core_web_sm)            │
│  Stages: Extract → Chunk → Embed → │  • SentenceTransformer (bge-small)   │
│          Concepts → Graph → Index  │  • faster-whisper (base.en/tiny.en)  │
│                                    │  • Optional Tesseract / Optional LLM │
├────────────────────────────────────┴──────────────────────────────────────┤
│                        PERSISTENCE & VECTOR LAYER                         │
│  • SQLite (WAL mode, FTS5 virtual table, foreign keys ON)                 │
│  • Vector Store: FAISS IndexFlatIP (primary) / NumPy .npy cosine (fallback│
│  • Local File Store: backend/data/uploads/<course_id>/                    │
└───────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Stack Compatibility Evaluation (Windows 10 / Python 3.12.6 / Node 24.15.0)

Before writing code, every recommended dependency was evaluated against the verified local environment (`Python 3.12.6`, `Node v24.15.0`, `npm 11.12.1`, **no MSVC `cl.exe`**, **no `nvidia-smi`**, **no system `ffmpeg`**, **no system `tesseract`**).

| Layer | Proposed Choice | Compatibility Risk on This Machine | Architectural Mitigation |
| --- | --- | --- | --- |
| **Frontend Runtime** | React + Vite + TS + Tailwind | Node 24 is newer than some legacy Vite 4/Tailwind plugins; `reactflow` v11 vs `@xyflow/react` v12; `recharts` v2 React 19 peer warnings. | Use **React 18.3.x**, **Vite 6+**, **Tailwind CSS 3.4** (PostCSS, zero native lightningcss friction), **`@xyflow/react` v12**, and **`recharts` v2.15+**. |
| **Backend Web** | Python Flask + Flask-CORS | Flask dev server is single-threaded if debug reloader runs carelessly with background threads. | Use `threaded=True`, disable Werkzeug reloader when running embedded worker threads (or guard worker init with `WERKZEUG_RUN_MAIN`), or serve with **Waitress** on Windows. |
| **Database** | SQLite + SQLAlchemy 2.x | Concurrent reads/writes between Flask request threads and background NLP workers cause `database is locked` under default journal mode. | Enable `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, `PRAGMA foreign_keys=ON`, and short-lived scoped sessions. |
| **Core Numeric / NLP** | `numpy`, `scikit-learn`, `spacy`, `nltk` | `numpy>=2.0` introduces C-ABI breaks for several downstream NLP/vector wheels (`faiss-cpu`, `torch`, older `spacy`). Missing `cl.exe` prevents compiling from sdist. | Pin **`numpy>=1.26.4,<2.0`** and prebuilt `win_amd64` wheels (`spacy>=3.7.5,<3.9`, `scikit-learn>=1.5,<1.7`). Run `--only-binary=:all:` check during Phase 1 install. |
| **PDF & DOCX** | `PyMuPDF` (`pymupdf`), `python-docx` | High compatibility; both publish Python 3.12 `win_amd64` wheels. | Stream large PDFs page-by-page to cap memory. |
| **Audio / Video** | `faster-whisper` + `FFmpeg` | System `ffmpeg.exe` is **NOT installed** in `PATH`. `faster-whisper` uses `ctranslate2` + PyAV (`av` wheel bundles FFmpeg libs), but explicit audio normalization/video demuxing needs a reliable binary. | Support `av` (bundled with `faster-whisper`), auto-detect `ffmpeg` in `PATH` or `IMAGEIO_FFMPEG_EXE` (`imageio-ffmpeg` pip wheel), and support direct `.srt`/`.vtt`/`.txt` upload fallback. |
| **OCR** | `pytesseract` + Tesseract | System `tesseract.exe` is **NOT installed** in `PATH`. | Strictly optional (`ENABLE_OCR=auto`). Auto-detect `shutil.which("tesseract")` or `TESSERACT_CMD`; if missing, skip OCR gracefully and mark low-text image pages `needs_ocr=True`. |
| **Embeddings** | `sentence-transformers` + `torch` | Default `pip install torch` downloads ~2.5 GB CUDA build useless on CPU-only machine. HuggingFace Hub download may fail offline. | Install **CPU-only PyTorch wheel** (`--index-url https://download.pytorch.org/whl/cpu`) or make `sentence-transformers` an optional requirement group; fallback seamlessly to `scikit-learn` TF-IDF + SVD (`TfidfVectorizer`). |
| **Semantic Search** | `FAISS` (`faiss-cpu`) | `faiss-cpu` Windows wheels occasionally lag minor Python/NumPy updates or fail without AVX2/ABI match. | Wrap retrieval behind a **`VectorIndex` abstraction**: use `faiss.IndexFlatIP` when importable, and fall back automatically to a persisted NumPy `float32` L2-normalized dot-product index (`exact_cosine.npy`). |
| **Optional LLM** | Free Gemini API / Ollama | Limited API budget and offline scenarios. | **Disabled by default.** Never required for concept extraction, search, QG, grading, or gap detection. Only invoked if explicitly configured by user. |

---

## 3. Frontend Architecture (`frontend/`)

### 3.1 Technology Stack
- **Framework:** React 18 + TypeScript (strict mode) + Vite
- **Styling:** Tailwind CSS 3.4 with clean semantic design tokens (light/dark-ready, accessible contrast, responsive layout)
- **Visualizations:**
  - `@xyflow/react` for interactive Concept & Prerequisite Graphs (pan/zoom, node color by mastery status, edge filtering by type, click node/edge → provenance inspector)
  - `recharts` for mastery distribution bars, gap severity breakdown, and lecture coverage timelines
- **Testing:** Vitest + React Testing Library + `@testing-library/user-event` + `msw` (or typed API client mocks)

### 3.2 Page & Component Map
1. **`CoursesPage` (`/`)**: Create/select courses, see lecture count, concept count, average mastery, and ingestion job badges.
2. **`LectureWorkspacePage` (`/courses/:courseId`)**:
   - Left rail: Ordered lectures list + upload dropzone (PDF, DOCX, TXT/MD, SRT/VTT, MP3/WAV/MP4).
   - Center tabs:
     - **Materials & Segments:** Uploaded files, live job progress bar, extracted segments viewer, OCR/transcription status.
     - **Concept Graph:** Interactive React Flow DAG of extracted concepts & relationships with mastery heatmap overlay.
     - **Concept Directory:** Searchable/sortable table of extracted concepts, importance scores, definitions, and cross-modal badges (`Slide` + `Audio`).
   - Right **Provenance Drawer:** Whenever any concept, edge, or search hit is clicked, displays exact source chunks, page numbers, timestamps, and a *"Mark Reviewed"* button.
3. **`SearchPage` (`/courses/:courseId/search`)**: Hybrid semantic + keyword search bar, modality/lecture filters, RRF score breakdown (lexical vs semantic), highlighted excerpts, and click-to-jump provenance.
4. **`AssessmentPage` (`/courses/:courseId/quiz`)**: Generate targeted quizzes (by lecture, concept, or *"Fix My Weakest Gaps"*), answer MCQ / True-False / Short-Answer items, view source-grounded explanations and rubric feedback immediately upon submission.
5. **`GapDashboardPage` (`/courses/:courseId/gaps`)**: Learner profile selector, overall readiness KPI cards, Recharts mastery/severity visualizations, Root-Cause Gap cards (showing *why* an advanced concept is failing due to an upstream prerequisite), and an ordered **Remediation Study Path** linking directly to source pages/timestamps.

---

## 4. Backend Architecture (`backend/`)

### 4.1 Layered Module Structure
- **API Layer (`app/api/`):** Thin Flask Blueprints validating JSON/multipart requests, returning consistent envelopes `{ "data": ..., "meta": ... }` or `{ "error": { "code", "message", "details" } }`.
- **Service Layer (`app/services/`):**
  - `ingestion/`: `PdfExtractor`, `DocxExtractor`, `TextSubtitleExtractor`, `AudioVideoTranscriber`, `IngestionOrchestrator`
  - `nlp/`: `TextChunker`, `ConceptExtractor`, `RelationExtractor`, `EmbeddingService`, `VectorIndex`, `HybridSearchEngine`, `QuestionGenerator`, `ResponseGrader`, `KnowledgeGapEngine`
  - `model_registry.py`: Thread-safe lazy loader tracking loaded models, memory footprint estimates, device (`cpu` vs `cuda`), and capability flags (`has_ffmpeg`, `has_tesseract`, `has_faiss`, `has_sentence_transformers`).
- **Worker Layer (`app/workers/`):**
  - Single-process `ThreadPoolExecutor(max_workers=1)` (configurable to 2) draining `ingestion_jobs` persisted in SQLite. Because heavy Whisper/embedding runs are CPU-bound, `max_workers=1` prevents RAM thrashing on 8–16 GB Windows laptops while keeping the Flask HTTP API responsive.
- **Persistence Layer (`app/models/`, `app/db.py`, `migrations/`):** SQLAlchemy 2.x declarative models, **Alembic** schema migrations (`render_as_batch=True` for lossless SQLite upgrades), conditional `FTS5` synchronization helpers, and FAISS/NumPy index persistence under `backend/data/indexes/<course_id>/`.

### 4.2 Core REST API Surface

| Domain | Endpoints | Purpose |
| --- | --- | --- |
| **System** | `GET /api/health`, `GET /api/capabilities` | Health check + live availability of `spacy`, `sentence_transformers`, `faiss`, `faster_whisper`, `ffmpeg`, `tesseract`, `cuda` |
| **Courses & Lectures** | `GET/POST /api/courses`, `GET/PATCH/DELETE /api/courses/:id`, `POST /api/courses/:id/lectures` | Course and ordered lecture management |
| **Materials & Jobs** | `POST /api/lectures/:id/materials`, `GET /api/materials/:id/segments`, `DELETE /api/materials/:id`, `GET /api/jobs/:id`, `POST /api/courses/:id/reprocess` | Upload multimodal files, poll background pipeline progress, inspect raw segments |
| **Concepts & Graph** | `GET /api/courses/:id/concepts`, `GET /api/concepts/:id`, `GET /api/courses/:id/graph` | List concepts, inspect mentions/provenance, fetch React Flow nodes & edges |
| **Search** | `GET /api/courses/:id/search?q=...&modality=...&lecture_id=...` | Hybrid FTS5 + dense RRF search with provenance coordinates |
| **Assessment** | `POST /api/courses/:id/quizzes/generate`, `GET /api/quizzes/:id`, `POST /api/quizzes/:id/submit` | Generate grounded quiz, submit answers, receive automated grading & explanations |
| **Knowledge Gaps** | `GET/POST /api/learners`, `GET /api/courses/:id/gaps?learner_id=...`, `POST /api/chunks/:id/review` | Manage learner profiles, inspect root-cause gaps + remediation path, log exposure |

---

## 5. Lazy Model Loading & Resource Budget

To guarantee fast startup (`< 3s`) and stay within CPU/RAM limits:
1. **`ModelRegistry` (`app/services/model_registry.py`):**
   - On startup, **zero ML weights** are loaded into RAM.
   - `get_spacy()` loads `en_core_web_sm` (disable unused `lemmatizer`? No, keep `tagger`, `parser`, `attribute_ruler`, `lemmatizer`, `ner` — ~45 MB RAM).
   - `get_embedder()` loads `BAAI/bge-small-en-v1.5` (384 dims, ~130 MB RAM) on first embedding/search request; falls back to TF-IDF if `sentence_transformers` is missing or `LECTURELENS_EMBED_BACKEND=tfidf`.
   - `get_whisper()` loads `faster-whisper` (`base.en` int8 ~200 MB RAM, or `tiny.en` ~100 MB RAM) only when an audio/video job runs, and exposes an explicit `unload_whisper()` hook after transcription finishes so memory is reclaimed before downstream NLP.
2. **Environment Configuration (`backend/.env`):**
   - `LECTURELENS_DEVICE=auto|cpu|cuda`
   - `LECTURELENS_WHISPER_MODEL=base.en` (`tiny.en` / `small.en`)
   - `LECTURELENS_EMBED_MODEL=BAAI/bge-small-en-v1.5`
   - `LECTURELENS_ENABLE_OCR=auto|off`
   - `LECTURELENS_OPTIONAL_LLM=off|gemini|ollama` (strictly off by default)

---

## 6. Source Provenance & Traceability Architecture

Traceability is a first-class invariant, not an afterthought. Every generated note, summary, extracted concept, relationship edge, search result, quiz question, answer evaluation, and revision recommendation must retain verifiable links back to original lecture sources:

```text
Material (file_name, sha256, modality)
  └── DocumentSegment (segment_index, page_number, section_path, paragraph_index, start_time_sec, end_time_sec, extraction_method)
        └── TextChunk (chunk_index, char_start, char_end, page_number, paragraph_index, start_time_sec, end_time_sec, text)
              ├── GeneratedNote / Summary (source_chunk_ids_json)
              ├── ConceptMention (concept_id, span_start, span_end, mention_type)
              ├── ConceptEdge (source_chunk_id, evidence_text, extraction_method)
              ├── Question & QuestionResponse Evaluation (source_chunk_id, concept_id, explanation, grading_detail_json)
              └── SearchResult & RemediationStep (chunk_id, exact citation badge)
```

Every UI component renders a clickable **Source Citation Pill** (e.g., `Slides_W3.pdf • p.12`, `Notes_W3.docx • §Virtual Memory ¶4`, or `Lecture_03.mp4 • 14:20–15:05 [chars 120–480]`) backed by `chunk_id` so the user can always verify the exact original sentence(s) and extraction method (`pymupdf`, `tesseract_ocr`, `python_docx`, `faster_whisper`).

---

## 7. Security & Reliability Architecture

1. **Upload Validation:** Enforce strict extension allowlists (`.pdf`, `.docx`, `.txt`, `.md`, `.srt`, `.vtt`, `.mp3`, `.wav`, `.m4a`, `.mp4`, `.mkv`, `.webm`), configurable `MAX_UPLOAD_MB` (default `25 MB` for docs, `250 MB` for A/V via `LECTURELENS_MAX_UPLOAD_MB`), and header/magic-byte validation (`%PDF-`, ZIP PK signature for `.docx`, audio/video container headers) before saving.
2. **Safe File Storage Paths:** Sanitize user filenames via `werkzeug.utils.secure_filename`, store under `<UPLOAD_ROOT>/<course_id>/<uuid4>_<safe_name>`, and assert `resolved_path.is_relative_to(upload_root)` to prevent path-traversal vulnerabilities.
3. **Corrupted & Unsupported File Handling:** Wrap extractors in typed `CorruptedMediaError` / `UnsupportedFormatError` handlers; clean up failed temporary files in `finally` blocks; record actionable user-facing `error_message` on `materials` and `ingestion_jobs` without crashing the worker thread.
4. **Background Job Failure States, Retries & Logging:** Jobs transition explicitly (`queued` → `running` → `retrying` → `completed` | `failed`) with configurable `max_retries` (default 2 for transient I/O locks), exponential backoff, and structured rotating logs (`backend/data/logs/lecturelens.log`) omitting sensitive env secrets.
5. **Secrets & Configuration:** All API keys (optional LLM keys), model names, and runtime limits live strictly in environment variables (`.env`, gitignored; `.env.example` committed) — never hardcoded in source or returned in `/api/capabilities`.

---

## 8. Windows 10 Setup & Deployment Strategy

1. **Development Mode (Two Local Terminals or Helper Script `scripts/dev.ps1`):**
   - Backend: Python `.venv` inside `backend/.venv`, running `python run.py` (Waitress or Flask threaded server on `http://127.0.0.1:5000`).
   - Frontend: Vite dev server (`npm run dev` on `http://127.0.0.1:5173`) with `/api` proxied in `vite.config.ts` to `http://127.0.0.1:5000` (eliminating CORS quirks).
2. **Single-Process Production Mode on Windows (`scripts/start_prod.ps1`):**
   - `npm run build` compiles static assets to `frontend/dist/`.
   - **Waitress** (`waitress-serve --host=127.0.0.1 --port=5000`) serves both `/api/*` and the built `frontend/dist/` SPA directly from Flask — zero IIS/Nginx/Docker required.
3. **Path & Encoding Safety:**
   - All file operations use `pathlib.Path` with `encoding="utf-8"` explicitly (critical on Windows where default locale encoding can be `cp1252`).
   - All temporary audio/image files use `tempfile.TemporaryDirectory` and clean up deterministically in `finally` blocks.
