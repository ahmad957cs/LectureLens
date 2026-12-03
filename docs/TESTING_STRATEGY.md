# Testing Strategy — LectureLens

## 1. Guiding Testing Principles

1. **Test Every Phase Before Moving On:** No phase is complete until its automated backend (`pytest`), frontend (`Vitest`), and integration checks pass cleanly.
2. **Real Processing Over Mocks for NLP Core:** Unit/integration tests for ingestion, chunking, concept extraction, graph construction, search, grading, and knowledge-gap detection must execute the **actual algorithms** on small, deterministic local fixtures (never stubbing out AI output with hardcoded JSON).
3. **Mock Only External/Optional Boundaries When Testing Resilience:** Test fallback behavior explicitly (e.g., simulating `tesseract=None`, `faiss=None`, or `sentence_transformers=None`) so graceful degradation is verified rather than assumed.
4. **Honest Reporting:** Never claim a test passes unless it was executed after the latest edit and observed passing without skipped assertions masking failures.

---

## 2. Test Layers & Tooling

| Layer | Framework | Scope | Location |
| --- | --- | --- | --- |
| **Backend Unit Tests** | `pytest` | Chunking span math, TextRank/TF-IDF, DAG cycle removal, RRF math, EWMA mastery & forgetting decay, negation guard | `backend/tests/unit/` |
| **Backend Integration Tests** | `pytest` + Flask `test_client` | SQLite WAL + FTS5 triggers, REST endpoints, background job lifecycle, file upload → extraction → DB persistence | `backend/tests/integration/` |
| **NLP & AI Quality Eval** | `pytest` (`-m eval`) | Concept P/R/F1, Search Recall@5 & MRR@10, Grader correlation & negation sensitivity, Planted-Gap root-cause accuracy | `backend/tests/eval/` |
| **Frontend Component & UI Tests** | `Vitest` + React Testing Library + `@testing-library/user-event` | Pages, forms, job polling states, React Flow graph wrapper, Search filters, Quiz submission, Gap Dashboard | `frontend/src/**/*.test.tsx` |
| **Type & Build Checks** | `tsc --noEmit` + `vite build` | Strict TypeScript correctness and production bundle integrity | `frontend/` |

---

## 3. Critical Test Scenarios by Subsystem

### 3.1 Database, Migrations & Provenance Integrity
- **Alembic Lossless Migration Test:** Initialize DB at revision N, seed non-empty `courses`, `lectures`, `learners`, and `materials`, run `alembic upgrade head`, and verify zero data loss and intact foreign keys.
- Foreign key cascades: deleting a `Material` removes its `DocumentSegment`s, `TextChunk`s, `ConceptMention`s, and `text_chunks_fts` entries without leaving orphan records.
- **Selective DAG Acyclicity:** Conflicting `PREREQUISITE_OF` signals are pruned into a valid DAG (`0` cycles), while legitimate cyclic semantic edges (`RELATED_TO`, `CONTRASTS_WITH`) are preserved.
- **Upload Security & Validation:** Reject disallowed extensions, oversized payloads, path-traversal filenames (`../../evil.pdf`), and corrupted/empty files gracefully with explicit failure states rather than crashing.
- SHA-256 duplicate upload detection: uploading identical file content flags or prevents silent duplicate indexing.

### 3.2 Multimodal Ingestion Fixtures (`backend/tests/fixtures/`)
- `sample_lecture.pdf`: 3-page programmatically generated PDF (via PyMuPDF) containing headings, definitions, and tables + 1 image-only page to verify `needs_ocr` flagging when Tesseract is absent.
- `sample_notes.docx`: Word document (via `python-docx`) with `Heading 1`/`Heading 2`, bullet definitions, and a comparison table.
- `sample_transcript.srt` & `sample_audio.wav`: Short synthesized/recorded speech fixture (~5–10 seconds WAV) to verify `faster-whisper` transcription and monotonic `start_time_sec` / `end_time_sec` timestamps.

### 3.3 Search & Vector Store Parity
- Verify `VectorIndex` with `FAISS` (`IndexFlatIP`) and `VectorIndex` with `NumPy` fallback return identical top-K chunk IDs and cosine scores within `1e-5` tolerance.
- Verify RRF combines FTS5 lexical hits and dense semantic hits accurately when a query uses synonyms not present verbatim in the text.

### 3.4 Question Generation & Semantic Grading
- **MCQ Distractor Invariant:** Correct answer never appears among distractors; distractors are distinct from canonical concept aliases.
- **Negation Sensitivity Test:** Given reference `"Deadlock requires circular wait and mutual exclusion"`, learner answer `"Deadlock does not require circular wait"` must score significantly lower (`< 0.50`, `is_correct=False`) than `"Deadlock occurs when circular wait and mutual exclusion hold"` (`>= 0.70`, `is_correct=True`).

### 3.5 Knowledge Gap Detection Simulation
- **Root-Cause Prerequisite Test:** Construct DAG `Paging -> Page Faults -> Thrashing`. Simulate learner failing `Thrashing` questions while `Paging` has low mastery (`0.30`). Assert `KnowledgeGapEngine` flags `Paging` in `root_cause_concept_ids` for `Thrashing` and orders `Paging` first in the Remediation Study Path.
- **Forgetting Decay Test:** Verify mastery decays monotonically as `last_assessed_at` ages by 7, 30, and 60 days.
- **Remediation Loop Test:** Marking recommended source chunks as reviewed increases `exposure_score`, and passing a follow-up quiz transitions status from `CRITICAL_GAP` → `NEEDS_REVIEW` / `MASTERED`.

---

## 4. Research Evaluation Protocol (Reproducible & Non-Fabricated)

All quantitative NLP/AI metrics reported for LectureLens must originate from executed runs of `backend/tests/eval/` against versioned, reproducible local datasets — **never estimated or fabricated**.

### 4.1 Measurable Metrics by Subsystem

| Subsystem | Measurable Metrics | Target / Reference Check |
| --- | --- | --- |
| **Concept Extraction** | `Precision@K`, `Recall@K`, `F1@K` (`K=10, 15`), Alias Deduplication Rate | Evaluated against human-annotated lecture key-concept gold JSON |
| **Semantic Search** | `Recall@5`, `MRR@10`, `nDCG@10`, Cross-Modal Hit Rate | Evaluated against query-to-chunk relevance pairs across PDF/DOCX/Audio |
| **Summarization & Notes** | `ROUGE-L`, Concept Coverage Ratio, **Citation Faithfulness Rate** (`% bullets resolving to valid chunk provenance`) | Evaluated against reference lecture summaries |
| **Question Quality** | Distractor Distinctness (`0` alias collisions), Source Grounding Cosine, Grader `Spearman ρ` & `MAE` vs human rubric scores, Negation-Inversion Accuracy | Evaluated on curated quiz + graded answer benchmark |
| **Knowledge-Gap Detection** | Planted Root-Cause Recovery (`Top-1` / `Top-3` Recall), Prerequisite Ordering Accuracy, Explanation Completeness (`100%` weak states cite evidence) | Evaluated via deterministic synthetic learner simulations (and labeled cohort data if available) |

### 4.2 Reproducible Datasets, Configs & Result Reporting
- **Dataset Manifest (`backend/tests/eval/datasets/manifest.json`):** Versioned fixture texts, annotated concept lists, query-relevance judgments, reference summaries, and rubric-graded student answers with SHA-256 checksums.
- **Experiment Config (`backend/tests/eval/configs/*.json`):** Captures exact model IDs (`en_core_web_sm`, `BAAI/bge-small-en-v1.5`, `base.en`), chunk size/overlap, RRF weights, EWMA `α`/`λ`, and random seed.
- **Automated Report Artifact:** Evaluation runner outputs a timestamped JSON + Markdown report (`backend/data/eval_reports/<run_id>.json`) recording environment (`python`, `cpu/cuda`), config hash, and exact observed scores — never hand-edited numbers.

---

## 5. Benchmark & Latency Acceptance Targets

| Metric | Target on Windows 10 CPU Baseline |
| --- | --- |
| Backend API Cold Start | `< 3.0 s` (no heavy models loaded at boot) |
| PDF + DOCX Ingestion + NLP (10 pages, ~30 chunks) | `< 8.0 s` (after `spacy`/`bge-small` warm) |
| Hybrid Search Query Latency (≤ 5,000 chunks) | `< 300 ms` |
| Quiz Generation (8 questions) | `< 2.0 s` |
| Knowledge Gap Recomputation (200 concepts) | `< 150 ms` |

---

## 6. Standard Test Execution Commands (From Phase 1+)

```powershell
# Backend unit & integration suite (fast, skips slow Whisper/HF download tests if marked)
cd backend
.\.venv\Scripts\python.exe -m pytest -m "not slow"

# Full backend suite including Whisper / embedding / NLP eval benchmarks
.\.venv\Scripts\python.exe -m pytest

# Frontend typecheck, unit tests, and production build
cd ..\frontend
npx tsc --noEmit
npm test -- --run
npm run build
```
