# Implementation Roadmap — LectureLens

All development follows **small, independently testable phases**. After every phase:
1. Run the phase's automated tests (`pytest` and/or `vitest`).
2. Verify functionality end-to-end against real inputs (no mocked AI metrics).
3. Update `PROJECT_STATUS.md` with observed test results and any new findings.

---

## Phase 0 — Architecture, Stack Evaluation & Planning *(Current — Completed)*
- **Deliverables:** `PROJECT_STATUS.md`, `README.md`, and 6 architecture documents in `docs/`.
- **Exit Criteria:** All docs internally consistent; Windows 10 / Python 3.12.6 / Node 24.15.0 / CPU-only compatibility risks documented; user approval obtained.

---

## Phase 1 — Foundation, Backend Core, Database Schema & Frontend Shell
- **Goal:** Establish runnable, tested skeleton with SQLite WAL schema, lazy `ModelRegistry`, system capability reporting, and React + TypeScript + Tailwind UI shell.
- **Backend Tasks:**
  - Create `backend/.venv`, pin Windows-safe `requirements.txt` (`numpy<2.0`, Flask, SQLAlchemy 2.x, Alembic, Waitress, pytest), verify wheel installation without MSVC.
  - Implement Flask app factory, env-var config loader, structured logging, SQLite connection pragmas (`WAL`, `foreign_keys=ON`, `busy_timeout=5000`), and conditional SQLite `FTS5` detection.
  - Implement SQLAlchemy ORM models (`courses`, `lectures`, `materials`, `ingestion_jobs`, `document_segments`, `text_chunks`, `concepts`, `concept_mentions`, `concept_edges`, `learners`, `quizzes`, `questions`, `quiz_attempts`, `question_responses`, `learner_concept_states`, `chunk_exposures`, `generated_notes`) and initial **Alembic** migration (`render_as_batch=True`).
  - Auto-seed default learner profile (`"Default Learner"`).
  - Implement `/api/health`, `/api/capabilities`, `/api/courses`, `/api/courses/:id/lectures`, `/api/learners`.
- **Frontend Tasks:**
  - Scaffold React 18 + Vite + TypeScript + Tailwind CSS 3.4 + React Router + Vitest + React Testing Library.
  - Configure Vite `/api` proxy to Flask `127.0.0.1:5000`.
  - Build app shell layout, system capability status badge, and `CoursesPage` (create/list/delete courses & lectures).
- **Exit Criteria / Tests:**
  - `pytest` passes DB schema, Alembic lossless upgrade, FTS5 detection, WAL pragma, and Course/Lecture CRUD API tests.
  - `vitest` passes `CoursesPage` render and form submission tests; `npm run build` succeeds cleanly.

---

## Phase 2 — Multimodal Ingestion Pipeline & Provenance Storage
- **Goal:** Real file upload, background SQLite job runner, multimodal extraction, and provenance-preserving segment viewer.
- **Backend Tasks:**
  - Install/verify `pymupdf`, `python-docx`, `faster-whisper`, optional `imageio-ffmpeg` / `pytesseract`.
  - Implement `ThreadPoolExecutor` job worker updating `ingestion_jobs` (`queued` → `running` → `retrying` → `completed`/`failed`, with `retry_count`/`max_retries` and structured logging) and `materials.status`.
  - Enforce upload security validation (extension allowlist, magic-byte/MIME verification, max file size, UUID + `secure_filename` safe paths, graceful handling of corrupted/unsupported files).
  - Implement `PdfExtractor` (PyMuPDF + optional Tesseract OCR when available, setting `needs_ocr` gracefully if absent).
  - Implement `DocxExtractor` (`Heading 1..4` section hierarchy + tables) and `TextSubtitleExtractor` (`.txt`, `.md`, `.srt`, `.vtt`).
  - Implement `AudioVideoTranscriber` (lazy `faster-whisper` `base.en` int8 CPU + VAD + timestamp merging, unloading Whisper after job completion).
  - Implement `POST /api/lectures/:id/materials`, `GET /api/jobs/:id`, `GET /api/materials/:id/segments`, `DELETE /api/materials/:id`.
- **Frontend Tasks:**
  - Build `LectureWorkspacePage` file upload dropzone, live polling job progress tracker, modality badges, and scrollable `DocumentSegment` provenance viewer (page numbers & timestamps).
- **Exit Criteria / Tests:**
  - `pytest` runs real extraction tests on sample `.pdf`, `.docx`, `.txt`, `.srt`, and short `.wav` fixtures (verifying exact segment metadata, SHA-256 deduplication, cascade deletion, and OCR-absent fallback).
  - `vitest` passes upload/job progress/segment viewer component tests.

---

## Phase 3 — NLP Processing, Concept Extraction & Relationship Graph
- **Goal:** Transform raw `DocumentSegment`s into `TextChunk`s, extract canonical concepts, infer typed relationships & DAG prerequisites, and visualize the graph interactively.
- **Backend Tasks:**
  - Install/verify `spacy` (`en_core_web_sm`), `nltk`, `scikit-learn`.
  - Implement `TextChunker` (sentence-aligned 180–280 token sliding window with exact `char_start`/`char_end` provenance).
  - Implement `ConceptExtractor` (spaCy noun chunks/NER + TF-IDF + TextRank + definitional/heading boost + cross-modal boost + alias canonicalization).
  - Implement `RelationExtractor` (lexical-syntactic patterns + temporal/PMI prerequisite inference + selective DAG cycle pruning on `PREREQUISITE_OF` only, preserving cyclic `RELATED_TO`/`CONTRASTS_WITH` edges + similarity).
  - Integrate stages into `IngestionOrchestrator` + `POST /api/courses/:id/reprocess`.
  - Expose `/api/courses/:id/concepts`, `/api/concepts/:id`, `/api/courses/:id/graph`.
- **Frontend Tasks:**
  - Build `@xyflow/react` interactive **Concept Knowledge Graph** (filter by edge type/lecture, search node, click node/edge to open Provenance Drawer showing exact source chunks & definitions).
  - Build Concept Directory table with cross-modal badges (`PDF` + `Audio`).
- **Exit Criteria / Tests:**
  - `pytest` verifies chunk span round-trip, real concept extraction precision on sample lecture fixture, DAG acyclicity on `PREREQUISITE_OF`, and graph API responses.
  - `vitest` verifies Concept Graph and Provenance Drawer rendering/interaction.

---

## Phase 4 — Hybrid Semantic Search & Cross-Modal Alignment
- **Goal:** Fast hybrid lexical + dense semantic search with Reciprocal Rank Fusion and jump-to-source provenance.
- **Backend Tasks:**
  - Install CPU PyTorch + `sentence-transformers` (`BAAI/bge-small-en-v1.5`) and `faiss-cpu` (if wheel compatible; always validate NumPy fallback too).
  - Implement `EmbeddingService` (lazy-loaded `bge-small-en-v1.5` with deterministic TF-IDF fallback).
  - Implement `VectorIndex` (`faiss.IndexFlatIP` primary + persisted `embeddings.npy` exact cosine fallback) with atomic file replacement.
  - Implement `HybridSearchEngine` fusing SQLite `FTS5` BM25 + dense vector scores via RRF (`GET /api/courses/:id/search`).
  - Implement cross-modal alignment surfacing related slide/note & transcript chunks sharing concepts.
- **Frontend Tasks:**
  - Build `SearchPage` with query input, modality & lecture filters, highlighted snippets, lexical vs semantic contribution indicators, and one-click Provenance Drawer preview.
- **Exit Criteria / Tests:**
  - `pytest` verifies FTS5 sync on insert/delete, FAISS & NumPy fallback parity (exact cosine match within `1e-5`), RRF ranking, and search recall on sample multi-modal fixture.
  - `vitest` tests SearchPage filtering, result cards, and provenance drawer opening.

---

## Phase 5 — Grounded Assessment Generation & Knowledge Gap Detection Engine
- **Goal:** Generate source-grounded diagnostic quizzes, grade objective & short-answer responses semantically, compute graph-propagated mastery + root-cause gaps, and render the Gap Dashboard.
- **Backend Tasks:**
  - Implement `QuestionGenerator` (definition cloze MCQ with similarity-bounded distractors, `ConceptEdge` reasoning questions, short-answer conceptual prompts with rubric keywords).
  - Implement `ResponseGrader` (exact MCQ/TF + semantic similarity + keyword coverage + `spaCy` negation guard).
  - Implement `KnowledgeGapEngine` (difficulty-weighted EWMA mastery, exponential forgetting decay, `PREREQUISITE_OF` propagation, root-cause attribution, topological remediation study path).
  - Expose `/api/courses/:id/quizzes/generate`, `/api/quizzes/:id`, `/api/quizzes/:id/submit`, `/api/courses/:id/gaps`, `/api/chunks/:id/review`.
- **Frontend Tasks:**
  - Build `AssessmentPage` (quiz target selector, interactive quiz runner, source-backed explanations + rubric breakdown).
  - Build `GapDashboardPage` (Recharts mastery bar/distribution charts, Root-Cause Gap cards showing upstream prerequisites, ordered Remediation Study Path with exact page/timestamp links & *"Mark Reviewed"* action).
  - Update Concept Graph node coloring to reflect live learner mastery status (`CRITICAL_GAP`, `NEEDS_REVIEW`, `MASTERED`, `UNASSESSED`).
- **Exit Criteria / Tests:**
  - `pytest` verifies distractor non-duplication, short-answer grading accuracy including negation inversion tests, synthetic learner planted-gap root-cause recovery, and full quiz-to-gap API flow.
  - `vitest` tests AssessmentPage submission/feedback and GapDashboardPage rendering.

---

## Phase 6 — Evaluation Benchmarks, Hardening & Windows Deployment
- **Goal:** Quantitative NLP quality & latency benchmarks, error-boundary hardening, Windows single-command startup scripts, and final documentation sign-off.
- **Tasks:**
  - Build reproducible NLP evaluation suite (`backend/tests/eval/`) measuring Concept P/R/F1, Search Recall@5 / MRR@10, Grader correlation, and Gap root-cause recovery on curated lecture fixtures.
  - Benchmark cold start, memory usage, and search latency on Windows 10 CPU.
  - Add Windows PowerShell scripts (`scripts/setup.ps1`, `scripts/dev.ps1`, `scripts/start_prod.ps1` using Waitress serving built `frontend/dist/`).
  - Final full `pytest` + `vitest` + `vite build` verification and `PROJECT_STATUS.md` completion update.
