# Database Design — LectureLens

## 1. Storage Engine, Migrations & Concurrency Configuration

- **Primary RDBMS:** SQLite 3 (bundled with Python 3.12.6) via SQLAlchemy 2.x ORM
- **Schema Migrations:** **Alembic** (`backend/migrations/`, `backend/alembic.ini`) configured with `render_as_batch=True` so SQLite schema evolutions (`ALTER TABLE`, column additions, constraint updates) run safely without dropping or losing existing user, course, lecture, or assessment data. Always back up `lecturelens.db` before destructive schema changes and verify upgrades against non-empty fixtures.
- **Database File:** `backend/data/lecturelens.db`
- **Mandatory SQLite Pragmas (executed on every SQLAlchemy connection checkout):**
  - `PRAGMA journal_mode=WAL;` (concurrent readers + background worker writer)
  - `PRAGMA synchronous=NORMAL;`
  - `PRAGMA foreign_keys=ON;` (cascade integrity across materials → segments → chunks → mentions/edges)
  - `PRAGMA busy_timeout=5000;`
- **Full-Text Search Index:** SQLite `FTS5` virtual table `text_chunks_fts` (created conditionally when SQLite compiles with `ENABLE_FTS5`, detected at startup/migration; falls back cleanly to `LIKE`/TF-IDF lexical search if FTS5 is unavailable).
- **Dense Vector Index:** Per-course vector store persisted on disk under `backend/data/indexes/<course_id>/`:
  - `index.faiss` (when `faiss-cpu` is installed) **or** `embeddings.npy` (`float32` normalized matrix fallback)
  - `chunk_ids.json` (1:1 positional mapping from vector row index `i` to `text_chunks.id`)
  - `meta.json` (`backend`, `model_name`, `dimension`, `updated_at`)

---

## 2. Entity-Relationship Overview

```text
courses ──< lectures ──< materials ──< document_segments ──< text_chunks
   │                                                               │
   ├──< concepts ──< concept_mentions >────────────────────────────┤
   │       │                                                       │
   │       ├──< concept_edges (source/target) >────────────────────┤
   │       │                                                       │
   │       └──< learner_concept_states >── learners                │
   │                                          │                    │
   ├──< quizzes ──< questions >───────────────┼────────────────────┘
   │       │                                  │
   │       └──< quiz_attempts ────────────────┤
   │               └──< question_responses    │
   │                                          │
   └──< ingestion_jobs                        └──< chunk_exposures
```

---

## 3. Relational Table Specifications

### 3.1 `courses`
| Column | Type | Constraints | Description |
| --- | --- | --- | --- |
| `id` | `INTEGER` | PK, Auto | Course identifier |
| `title` | `VARCHAR(200)` | NOT NULL | Course title |
| `code` | `VARCHAR(40)` | NULL | Course code (e.g., `CS301`) |
| `description` | `TEXT` | NULL | Optional summary |
| `created_at` | `DATETIME` | NOT NULL, UTC | Creation timestamp |
| `updated_at` | `DATETIME` | NOT NULL, UTC | Last update timestamp |

### 3.2 `lectures`
| Column | Type | Constraints | Description |
| --- | --- | --- | --- |
| `id` | `INTEGER` | PK, Auto | Lecture/module identifier |
| `course_id` | `INTEGER` | FK → `courses.id` ON DELETE CASCADE, INDEX | Parent course |
| `title` | `VARCHAR(200)` | NOT NULL | Lecture title |
| `order_index` | `INTEGER` | NOT NULL, DEFAULT 1 | Chronological order (crucial for prerequisite directionality) |
| `description` | `TEXT` | NULL | Optional notes |
| `created_at` | `DATETIME` | NOT NULL, UTC | Creation timestamp |

### 3.3 `materials`
| Column | Type | Constraints | Description |
| --- | --- | --- | --- |
| `id` | `INTEGER` | PK, Auto | Uploaded material ID |
| `lecture_id` | `INTEGER` | FK → `lectures.id` ON DELETE CASCADE, INDEX | Parent lecture |
| `filename` | `VARCHAR(255)` | NOT NULL | Original display filename |
| `storage_path` | `VARCHAR(512)` | NOT NULL | Relative path under `backend/data/uploads/` |
| `file_sha256` | `VARCHAR(64)` | NOT NULL, INDEX | Content hash for deduplication & integrity |
| `file_size_bytes` | `INTEGER` | NOT NULL | Size in bytes |
| `modality` | `VARCHAR(32)` | NOT NULL | `pdf`, `docx`, `text`, `subtitle`, `audio`, `video` |
| `mime_type` | `VARCHAR(100)` | NULL | Detected MIME type |
| `status` | `VARCHAR(32)` | NOT NULL, DEFAULT `'pending'` | `pending`, `processing`, `ready`, `failed` |
| `error_message` | `TEXT` | NULL | Failure detail if `failed` |
| `metadata_json` | `TEXT` | NULL | JSON (`page_count`, `duration_sec`, `ocr_pages`, `whisper_model`) |
| `created_at` | `DATETIME` | NOT NULL, UTC | Upload timestamp |

### 3.4 `ingestion_jobs`
| Column | Type | Constraints | Description |
| --- | --- | --- | --- |
| `id` | `INTEGER` | PK, Auto | Job ID |
| `course_id` | `INTEGER` | FK → `courses.id` ON DELETE CASCADE, INDEX | Target course |
| `material_id` | `INTEGER` | FK → `materials.id` ON DELETE CASCADE, NULL | Target material (null for course-wide reindex) |
| `job_type` | `VARCHAR(32)` | NOT NULL | `ingest_material`, `rebuild_course_graph`, `reindex_vectors` |
| `status` | `VARCHAR(32)` | NOT NULL, DEFAULT `'queued'` | `queued`, `running`, `retrying`, `completed`, `failed` |
| `current_stage` | `VARCHAR(64)` | NOT NULL, DEFAULT `'queued'` | `extracting`, `chunking`, `extracting_concepts`, `building_graph`, `indexing_vectors` |
| `progress_pct` | `INTEGER` | NOT NULL, DEFAULT 0 | `0..100` |
| `retry_count` | `INTEGER` | NOT NULL, DEFAULT 0 | Number of retry attempts executed |
| `max_retries` | `INTEGER` | NOT NULL, DEFAULT 2 | Maximum transient retries before terminal `failed` |
| `log_json` | `TEXT` | NULL | Stage timings & capability warnings (e.g., OCR skipped) |
| `error_message` | `TEXT` | NULL | Safe diagnostic error message on failure |
| `started_at` | `DATETIME` | NULL | Execution start |
| `finished_at` | `DATETIME` | NULL | Execution end |
| `created_at` | `DATETIME` | NOT NULL, UTC | Enqueue timestamp |

### 3.5 `document_segments`
Raw extracted structural units before/alongside chunking.

| Column | Type | Constraints | Description |
| --- | --- | --- | --- |
| `id` | `INTEGER` | PK, Auto | Segment ID |
| `material_id` | `INTEGER` | FK → `materials.id` ON DELETE CASCADE, INDEX | Source material |
| `segment_index` | `INTEGER` | NOT NULL | Sequential 0-based order within material |
| `page_number` | `INTEGER` | NULL | 1-based page number (PDF) |
| `section_path` | `VARCHAR(300)` | NULL | Heading breadcrumb (e.g., `Chapter 2 > Virtual Memory`) |
| `paragraph_index` | `INTEGER` | NULL | 0-based paragraph/block index (DOCX/Text) |
| `start_time_sec` | `FLOAT` | NULL | Start timestamp (Audio/Video/Subtitle) |
| `end_time_sec` | `FLOAT` | NULL | End timestamp (Audio/Video/Subtitle) |
| `extraction_method` | `VARCHAR(40)` | NOT NULL | `pymupdf`, `tesseract_ocr`, `python_docx`, `faster_whisper`, `subtitle_parser`, `plain_text` |
| `needs_ocr` | `BOOLEAN` | NOT NULL, DEFAULT `0` | True if PDF page had image content with minimal text and OCR was unavailable/off |
| `confidence` | `FLOAT` | NULL | Transcription/OCR confidence if available |
| `raw_text` | `TEXT` | NOT NULL | Normalized UTF-8 extracted text |

### 3.6 `text_chunks`
Retrieval and NLP unit (target 180–280 tokens).

| Column | Type | Constraints | Description |
| --- | --- | --- | --- |
| `id` | `INTEGER` | PK, Auto | Chunk ID |
| `course_id` | `INTEGER` | FK → `courses.id` ON DELETE CASCADE, INDEX | Denormalized for fast course queries |
| `lecture_id` | `INTEGER` | FK → `lectures.id` ON DELETE CASCADE, INDEX | Parent lecture |
| `material_id` | `INTEGER` | FK → `materials.id` ON DELETE CASCADE, INDEX | Source material |
| `segment_id` | `INTEGER` | FK → `document_segments.id` ON DELETE CASCADE, INDEX | Primary originating segment |
| `chunk_index` | `INTEGER` | NOT NULL | Order within material |
| `heading_path` | `VARCHAR(300)` | NULL | Nearest active heading context |
| `page_number` | `INTEGER` | NULL | Provenance page number |
| `paragraph_index` | `INTEGER` | NULL | Provenance DOCX/text paragraph index |
| `start_time_sec` | `FLOAT` | NULL | Provenance start time |
| `end_time_sec` | `FLOAT` | NULL | Provenance end time |
| `char_start` | `INTEGER` | NOT NULL | Start char offset inside `segment.raw_text` |
| `char_end` | `INTEGER` | NOT NULL | End char offset inside `segment.raw_text` |
| `token_count` | `INTEGER` | NOT NULL | Word/subword count |
| `text` | `TEXT` | NOT NULL | Chunk text |

**FTS5 Virtual Table (`text_chunks_fts`):**
```sql
CREATE VIRTUAL TABLE IF NOT EXISTS text_chunks_fts USING fts5(
    chunk_id UNINDEXED,
    course_id UNINDEXED,
    heading_path,
    text,
    tokenize='porter unicode61'
);
```

### 3.7 `concepts` & `concept_mentions`
| Table | Key Columns | Description |
| --- | --- | --- |
| `concepts` | `id`, `course_id` (FK), `canonical_name`, `normalized_key` (UNIQUE with `course_id`), `aliases_json`, `importance_score` (0..1), `definition_snippet`, `definition_chunk_id` (FK nullable), `mention_count`, `modality_flags_json` (`["pdf","audio"]`), `extraction_method` | Canonical domain concept per course |
| `concept_mentions` | `id`, `concept_id` (FK CASCADE), `chunk_id` (FK CASCADE), `lecture_id` (FK CASCADE), `surface_form`, `span_start`, `span_end`, `is_definition` (BOOL), `confidence` | Exact provenance linking concept → chunk span |

### 3.8 `concept_edges`
| Column | Type | Constraints | Description |
| --- | --- | --- | --- |
| `id` | `INTEGER` | PK, Auto | Edge ID |
| `course_id` | `INTEGER` | FK → `courses.id` ON DELETE CASCADE, INDEX | Course scope |
| `source_concept_id` | `INTEGER` | FK → `concepts.id` ON DELETE CASCADE, INDEX | Source concept |
| `target_concept_id` | `INTEGER` | FK → `concepts.id` ON DELETE CASCADE, INDEX | Target concept |
| `relation_type` | `VARCHAR(32)` | NOT NULL | `PREREQUISITE_OF`, `IS_A`, `PART_OF`, `CONTRASTS_WITH`, `RELATED_TO` |
| `weight` | `FLOAT` | NOT NULL | Strength / confidence (`0.0..1.0`) |
| `evidence_chunk_id` | `INTEGER` | FK → `text_chunks.id` ON DELETE SET NULL, NULL | Supporting chunk |
| `evidence_text` | `TEXT` | NULL | Exact sentence/snippet justifying the edge |
| `extraction_method` | `VARCHAR(48)` | NOT NULL | `lexical_pattern`, `temporal_pmi`, `embedding_similarity` |

Unique constraint on `(course_id, source_concept_id, target_concept_id, relation_type)`.

### 3.9 Assessment & Knowledge Gap Tables
| Table | Key Columns | Description |
| --- | --- | --- |
| `learners` | `id`, `name`, `email` (nullable), `created_at` | Local learner profiles (default learner auto-created in Phase 1) |
| `quizzes` | `id`, `course_id` (FK), `learner_id` (FK), `title`, `target_mode` (`lecture`, `concept`, `weak_gaps`), `created_at` | Generated diagnostic session |
| `questions` | `id`, `quiz_id` (FK CASCADE), `concept_id` (FK SET NULL), `source_chunk_id` (FK SET NULL), `question_type` (`mcq`, `true_false`, `short_answer`), `bloom_level` (`remember`, `understand`, `analyze`), `difficulty` (`0.1..1.0`), `prompt`, `options_json`, `correct_answer`, `rubric_keywords_json`, `reference_answer`, `explanation`, `generation_method` | Grounded diagnostic item |
| `quiz_attempts` | `id`, `quiz_id` (FK CASCADE), `learner_id` (FK CASCADE), `score_pct`, `submitted_at` | Completed assessment submission |
| `question_responses` | `id`, `attempt_id` (FK CASCADE), `question_id` (FK CASCADE), `learner_answer`, `is_correct` (BOOL), `score` (`0.0..1.0`), `grading_detail_json` (includes `source_chunk_id`, `matched_keywords`, `missing_keywords`, `negation_warning`), `response_time_sec` | Per-item answer and provenance-linked semantic grading breakdown |
| `learner_concept_states` | `id`, `learner_id` (FK CASCADE), `concept_id` (FK CASCADE), `direct_mastery` (`0..1`), `prerequisite_readiness` (`0..1`), `effective_mastery` (`0..1`), `exposure_score` (`0..1`), `gap_severity` (`0..1`), `status` (`UNASSESSED`, `CRITICAL_GAP`, `NEEDS_REVIEW`, `MASTERED`), `gap_explanation` (TEXT), `evidence_json` (supporting quiz/chunk IDs), `root_cause_concept_ids_json`, `recommended_chunk_ids_json`, `attempts_count`, `correct_count`, `last_assessed_at`, `updated_at` | Unique `(learner_id, concept_id)` transparent diagnostic mastery estimate, explanation, and revision recommendations |
| `chunk_exposures` | `id`, `learner_id` (FK CASCADE), `chunk_id` (FK CASCADE), `reviewed_at` | Tracks chunks marked as reviewed by learner |
| `generated_notes` | `id`, `course_id` (FK CASCADE), `lecture_id` (FK CASCADE), `note_type` (`summary`, `revision_note`), `title`, `content`, `source_chunk_ids_json`, `generation_method`, `created_at` | Any generated summary or revision note with explicit `source_chunk_ids` provenance |

---

## 4. Index Synchronization & Idempotency Rules

1. **Material Deletion:** Deleting a `Material` cascades in SQLite to `document_segments`, `text_chunks`, `concept_mentions`, and clears `text_chunks_fts` rows via application service transaction, then marks the course graph/vector index dirty or rebuilds incrementally.
2. **Re-indexing:** Course-level concept/graph rebuild clears prior auto-extracted `concept_edges` and `concepts` for that course cleanly inside a single DB transaction before inserting fresh results, while preserving `learners` and historical `quiz_attempts` (orphaned `concept_id` safely nulled or remapped by `normalized_key`).
3. **Vector Store Consistency:** `VectorIndex.rebuild(course_id)` writes to a temporary file (`index.faiss.tmp` / `embeddings.npy.tmp`) and atomically replaces the target file (`os.replace`) after DB commit.
