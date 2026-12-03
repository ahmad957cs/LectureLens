# Project Requirements — LectureLens

## 1. Vision & Problem Statement

Students frequently learn from fragmented course materials: recorded lecture videos, slide decks (PDF), textbook chapters, and instructor notes (DOCX/Markdown). Reviewing hours of recordings or hundreds of slides to identify what concepts exist, how prerequisites connect, and *why* a topic feels confusing is slow and unstructured.

**LectureLens** solves this by:
1. Ingesting multimodal course materials into unified, time- and page-indexed text chunks.
2. Extracting canonical concepts and typed relationships (including prerequisite dependencies).
3. Providing hybrid semantic + keyword search with direct jump-to-source provenance.
4. Generating source-grounded diagnostic questions and grading both objective and short-answer responses.
5. Detecting **personalized knowledge gaps** — distinguishing surface errors from missing upstream prerequisites — and recommending exact lecture segments to review.

---

## 2. Target Users & Primary Personas

1. **University / Self-Directed Learner:** Uploads weekly lectures (slides + recordings + notes), explores concept maps, searches across modalities, takes adaptive diagnostics, and receives a personalized remediation plan.
2. **Instructor / Teaching Assistant (Secondary):** Inspects extracted concept coverage across lectures, verifies prerequisite alignment, and exports grounded review quizzes.

---

## 3. Functional Requirements

### FR-1: Course & Material Workspace Management
- **FR-1.1:** Users can create, edit, list, and delete **Courses** (e.g., *CS301: Operating Systems*) and **Lectures / Modules** ordered chronologically (`order_index`).
- **FR-1.2:** Users can upload multimodal files into a lecture:
  - Documents: `.pdf`, `.docx`, `.txt`, `.md`
  - Transcripts/Captions: `.srt`, `.vtt`
  - Audio/Video: `.mp3`, `.wav`, `.m4a`, `.mp4`, `.mkv`, `.webm`
- **FR-1.3:** Files are stored locally under `backend/data/uploads/<course_id>/` with SHA-256 content hashes to detect duplicates and guarantee provenance integrity.
- **FR-1.4:** Ingestion and NLP processing run asynchronously as tracked background jobs with live progress (`queued`, `running`, `completed`, `failed`) and per-stage status.

### FR-2: Multimodal Extraction & Provenance
- **FR-2.1 (PDF):** Extract text page-by-page using PyMuPDF preserving `page_number` and section/block order. Detect image-only/low-text pages (`needs_ocr`) and optionally run Tesseract OCR when installed and enabled.
- **FR-2.2 (DOCX):** Extract headings (`Heading 1..4`), paragraphs, and tables using `python-docx` preserving `section_path` and `paragraph_index`.
- **FR-2.3 (Audio/Video):** Transcribe locally using `faster-whisper` (with VAD filtering) into timestamped segments (`start_time_sec`, `end_time_sec`). If FFmpeg is required for container demuxing, use bundled `imageio-ffmpeg` or system `ffmpeg`.
- **FR-2.4 (Provenance Contract):** Every `TextChunk` must retain immutable references to its parent `Material` and `DocumentSegment` (`page_number`, `section_path`, `start_time_sec`, `end_time_sec`, `char_start`, `char_end`, `extraction_method`).

### FR-3: NLP Concept Extraction & Relationship Graph
- **FR-3.1:** Segment ingested text into overlapping, sentence-aligned `TextChunk`s (target 180–280 tokens).
- **FR-3.2:** Extract and canonicalize key domain concepts per lecture and across the course, storing aliases, importance scores, definition snippets, and exact `ConceptMention` spans.
- **FR-3.3:** Detect typed relationships between concepts:
  - `PREREQUISITE_OF` (directed, enforced acyclic within a course)
  - `IS_A`, `PART_OF`, `CONTRASTS_WITH` (pattern-evidenced; bidirectional/cyclic semantic links permitted)
  - `RELATED_TO` (distributional/co-occurrence similarity; cyclic clusters permitted)
- **FR-3.4:** Render an interactive **Concept Knowledge Graph** (React Flow) with filtering by lecture, mastery status, edge type, and click-to-inspect source evidence.

### FR-4: Hybrid Semantic Search & Cross-Modal Linking
- **FR-4.1:** Users can search across all materials in a course or lecture using natural-language queries or concept filters.
- **FR-4.2:** Search combines sparse lexical matching (SQLite FTS5 BM25 / TF-IDF) and dense semantic embeddings via Reciprocal Rank Fusion (RRF).
- **FR-4.3:** Results display highlighted text snippets, modality badges (`VIDEO`, `PDF`, `DOCX`), matched concepts, and exact coordinates (e.g., `Slide p.14` or `Video 18:42–19:15`).
- **FR-4.4:** Cross-modal alignment links concepts appearing in both slides/notes and spoken transcripts so learners can jump seamlessly between reading and listening.

### FR-5: Source-Grounded Assessment & Grading
- **FR-5.1:** Generate diagnostic quizzes targeted at a lecture, a specific concept, or detected weak concepts.
- **FR-5.2:** Support at least three genuine locally generated question formats:
  1. **Concept Cloze / Definition MCQ** (with embedding-selected plausible distractors).
  2. **Relationship / Prerequisite MCQ or True-False** (derived from verified `ConceptEdge`s).
  3. **Short-Answer Conceptual Recall** (graded via semantic similarity + required key-concept coverage + negation awareness).
- **FR-5.3:** Every question stores its `source_chunk_id`, `concept_id`, and evidence-backed explanation; learners can inspect the source excerpt after submitting.
- **FR-5.4:** Optional external LLM enhancement (e.g., Gemini free tier or local Ollama) is strictly opt-in, disabled by default, and never required for core assessment functionality.

### FR-6: Personalized Knowledge Gap Detection & Remediation
- **FR-6.1:** Track per-learner, per-concept diagnostic mastery estimates (`direct_mastery`, `prerequisite_readiness`, `effective_mastery`, `gap_severity`, `status`, `gap_explanation`, `evidence_json`, `last_assessed_at`), explicitly surfaced as transparent evidence-based estimates rather than claims of absolute psychometric accuracy.
- **FR-6.2:** Propagate mastery signals across the `PREREQUISITE_OF` DAG so failing an advanced concept while having low/unverified upstream mastery flags the upstream concept as a **Root-Cause Knowledge Gap**.
- **FR-6.3:** Present a **Knowledge Gap Dashboard** (Recharts visualizations + prioritized gap list) showing mastery distribution, weak concept clusters, and an ordered **Remediation Study Path** pointing directly to the exact lecture segments/pages/timestamps to review.
- **FR-6.4:** Learners can mark chunks/segments as reviewed (`exposure_score`) and retake targeted micro-quizzes to verify gap closure.

---

## 4. Non-Functional Requirements

| ID | Category | Requirement |
| --- | --- | --- |
| **NFR-1** | Authenticity | Zero fake/hardcoded AI outputs. If a model/binary is unavailable, either use the documented real fallback (e.g., TF-IDF/NumPy) or surface a clear status message. |
| **NFR-2** | Local & Free | Core workflow must operate 100% offline/locally after initial package & small model download, with $0 mandatory API cost. |
| **NFR-3** | Hardware Compatibility | Must run on Windows 10, Python 3.12.6, Node 24.15.0, CPU-only (no CUDA GPU required); optional GPU used automatically if PyTorch CUDA is present. |
| **NFR-4** | Memory & Startup | Backend API cold-start < 3 seconds (lazy model loading). Peak RSS during document NLP < 1.5 GB; during `faster-whisper base.en` transcription < 2.5 GB. |
| **NFR-5** | Data Integrity | SQLite with WAL mode and foreign-key enforcement; atomic job status updates; idempotent re-indexing without orphan vectors or edges. |
| **NFR-6** | Latency Targets | Search query < 300 ms (corpus ≤ 20k chunks); quiz generation (5–10 items) < 2 s; knowledge-gap recomputation < 150 ms. |
| **NFR-7** | Testability | Every phase ships with automated backend (`pytest`) and frontend (`Vitest`) tests; NLP stages include quantitative evaluation harnesses. |

---

## 5. Out of Scope (Initial Release)

- Multi-tenant cloud authentication / OAuth / enterprise SSO (single-workspace multi-learner profile selector in SQLite is sufficient).
- Real-time live microphone streaming transcription during an active class (focus is post-lecture / uploaded recordings & files).
- Automated video rendering or slide OCR layout reconstruction beyond text extraction + optional page OCR.
- Distributed task brokers (Celery/Redis/Docker) — replaced by an embedded Windows-friendly SQLite-backed worker pool.
