# AI & NLP Pipeline Specification — LectureLens

Every AI/NLP capability in LectureLens is designed to execute **genuinely and locally** on CPU (with optional CUDA acceleration), with explicit provenance tracking, quantitative evaluation methods, and deterministic fallbacks. **No fake, static, or placeholder AI outputs are permitted.**

---

## Pipeline Overview

```text
[Uploaded File]
   │
   ├─► 1. Multimodal Ingestion (PyMuPDF / python-docx / faster-whisper / SRT-TXT / optional Tesseract)
   │      ▼ DocumentSegment[]
   ├─► 2. Preprocessing & Pedagogical Chunking (spaCy sentencizer + sliding token window)
   │      ▼ TextChunk[] + SQLite FTS5
   ├─► 3. Concept Extraction & Canonicalization (spaCy NP/NER + TF-IDF + TextRank + Structural Boost)
   │      ▼ Concept[] + ConceptMention[]
   ├─► 4. Relationship & Prerequisite Detection (Lexical Patterns + Temporal/PMI Asymmetry + Embeddings + DAG Pruning)
   │      ▼ ConceptEdge[]
   ├─► 5. Dense Embedding & Hybrid Semantic Search (bge-small-en-v1.5 + FAISS / NumPy + BM25 RRF)
   │      ▼ SearchResult[] with provenance
   ├─► 6. Grounded Question Generation & Semantic Grading (Dependency Cloze + Edge Reasoning + Rubric Scorer)
   │      ▼ Quiz + Question[] + Graded Response[]
   └─► 7. Personalized Knowledge Gap Detection (Graph-Propagated EWMA Mastery + Forgetting Decay + Topological Remediation)
          ▼ LearnerConceptState[] + Root-Cause Gaps + Study Path
```

---

## Feature-by-Feature Specification

### 1. Multimodal Ingestion & Transcription

#### 1A. PDF Extraction (+ Optional OCR)
- **Algorithm / Model:** PyMuPDF (`fitz`) `page.get_text("blocks")` sorted top-to-bottom, left-to-right, preserving `page_number`. Pages with `< 50` alphanumeric characters and `>= 1` embedded raster image trigger optional **Tesseract OCR** (`pytesseract` at 200 DPI rendered via PyMuPDF `get_pixmap`).
- **Input:** Uploaded `.pdf` file path.
- **Output:** Ordered `DocumentSegment[]` with `page_number`, `raw_text`, `extraction_method` (`pymupdf` or `tesseract_ocr`), `needs_ocr` boolean.
- **Evaluation Method:** Text coverage ratio (% pages yielding coherent text) and Character Error Rate (CER) on benchmark scanned/digital slide fixtures.
- **Fallback:** If `tesseract.exe` is not found in `PATH` or `ENABLE_OCR=off`, skip OCR cleanly, emit PyMuPDF text (if any), and set `needs_ocr=True` + job warning so the UI surfaces why scanned pages were skipped.

#### 1B. DOCX & Text/Subtitle Extraction
- **Algorithm / Model:** `python-docx` paragraph iterator tracking `Heading 1..4` style stack into `section_path` (`"Unit 1 > Paging"`), plus table cell extraction serialized as pipe-delimited rows. Subtitles (`.srt`, `.vtt`) parsed via deterministic regex/timestamp parser into `start_time_sec` / `end_time_sec` segments; `.txt`/`.md` split on Markdown headings (`#`..`####`) or blank-line paragraphs.
- **Input:** `.docx`, `.txt`, `.md`, `.srt`, `.vtt` files.
- **Output:** Ordered `DocumentSegment[]` with `section_path` or timestamps.
- **Evaluation Method:** Structural preservation check (headings, table text, monotonic timestamps) against fixture documents.
- **Fallback:** Plain UTF-8 line reader (with `chardet` / `utf-8-sig` / `cp1252` decode fallback) if formatting tags are malformed.

#### 1C. Audio / Video Speech Transcription
- **Algorithm / Model:** `faster-whisper` (`CTranslate2` backend, default `base.en`, configurable `tiny.en` / `small.en`, `compute_type="int8"` on CPU, `"float16"` on CUDA) with Silero VAD (`vad_filter=True`, `min_silence_duration_ms=500`). Adjacent short Whisper segments are merged up to ~30 seconds or sentence end for cleaner pedagogical context. Audio demuxing uses PyAV (bundled with `faster-whisper`) or `ffmpeg` (`PATH` / `imageio-ffmpeg`) to normalize to 16 kHz mono WAV when needed.
- **Input:** `.mp3`, `.wav`, `.m4a`, `.mp4`, `.mkv`, `.webm`.
- **Output:** Timestamped `DocumentSegment[]` (`start_time_sec`, `end_time_sec`, `raw_text`, `confidence` from avg logprob, `extraction_method="faster_whisper"`).
- **Evaluation Method:** Word Error Rate (WER) on short reference lecture audio fixture; timestamp monotonicity (`start <= end`, non-decreasing); CPU real-time factor (RTF).
- **Fallback:** If `faster-whisper` cannot run or user disables heavy audio models (`LECTURELENS_WHISPER_MODEL=off`), accept `.srt`/`.vtt`/`.txt` transcript upload directly with identical downstream timestamps.

---

### 2. Preprocessing & Pedagogical Chunking

- **Algorithm / Model:**
  1. Unicode NFKC normalization, de-hyphenation across line breaks, whitespace cleanup.
  2. Sentence segmentation using `spaCy` (`en_core_web_sm` parser/sentencizer).
  3. Greedy sentence-preserving sliding window targeting **180–280 tokens** (whitespace/word-piece approximate) with **35-token overlap**, hard-splitting on major heading changes or time gaps `> 15s` in recordings.
- **Input:** `DocumentSegment[]` for a `Material`.
- **Output:** `TextChunk[]` retaining exact `segment_id`, `char_start`, `char_end`, `page_number`, `heading_path`, `start_time_sec`, `end_time_sec`, `token_count`.
- **Evaluation Method:** Zero mid-sentence splits (except single sentences > 320 tokens), 100% character span round-trip verification (`segment.raw_text[char_start:char_end]` aligns with chunk core text).
- **Fallback:** `nltk.tokenize.sent_tokenize` (Punkt) or regex sentence splitter if `spaCy` is unavailable.

---

### 3. Concept Extraction & Canonicalization

- **Algorithm / Model:** Hybrid multi-signal keyphrase extraction (`ConceptExtractor`):
  1. **Candidate Generation:** `spaCy` noun chunks + POS-filtered n-grams `(ADJ|NOUN){0,3} NOUN` (length 1–4 tokens) + selected NER types (`ORG`, `PRODUCT`, `LAW`, `EVENT`, `WORK_OF_ART`), filtering stopwords, generic discourse nouns (`"lecture"`, `"slide"`, `"example"`, `"today"`), and pure numbers.
  2. **Multi-Signal Scoring (`0.0..1.0`):**
     - `0.35 * corpus_tfidf`: `scikit-learn` `TfidfVectorizer` across course chunks.
     - `0.25 * textrank_score`: Undirected word/phrase co-occurrence graph (window = 5 tokens) solved via power iteration (`d=0.85`).
     - `0.25 * structural_definitional_boost`: Boosts terms appearing in `heading_path` or matching definitional patterns (`"<TERM> is defined as..."`, `"<TERM> refers to..."`, `"called <TERM>"`).
     - `0.15 * cross_modal_bonus`: Boosts concepts evidenced in ≥ 2 modalities (e.g., both PDF slides and spoken transcript).
  3. **Canonicalization & Deduplication:** Lemmatize head nouns + strip leading determiners; merge variants whose normalized forms match (acronym expansion e.g. `CPU` / `Central Processing Unit` when defined together) or whose embedding cosine similarity `>= 0.88` into one canonical `Concept` with `aliases_json`.
- **Input:** `TextChunk[]` for a course.
- **Output:** Ranked `Concept[]` + `ConceptMention[]` (`chunk_id`, `span_start`, `span_end`, `is_definition`).
- **Evaluation Method:** Precision@15, Recall@15, F1 against curated ground-truth concept lists on sample CS/Science lecture fixtures; duplicate alias rate.
- **Fallback:** `NLTK` POS tagger + `TfidfVectorizer` + TextRank without `spaCy` or dense embeddings.

---

### 4. Concept Relationship & Prerequisite Graph Detection

- **Algorithm / Model:** Multi-channel relation extractor (`RelationExtractor`):
  1. **Lexical-Syntactic Pattern Matcher (`IS_A`, `PART_OF`, `CONTRASTS_WITH`, `PREREQUISITE_OF`):** Regex + `spaCy` dependency cues over sentences containing ≥ 2 extracted concepts:
     - `IS_A`: `"X is a type/kind/form of Y"`, `"X such as Y"`
     - `PART_OF`: `"X consists of Y"`, `"Y is a component/layer of X"`
     - `CONTRASTS_WITH`: `"unlike X, Y"`, `"X vs. Y"`, `"whereas X ... Y"`
     - `PREREQUISITE_OF`: `"X requires understanding Y"`, `"before X, we need Y"`, `"building on Y, X"`
  2. **Directional Prerequisite Inference (`PREREQUISITE_OF`):**
     For concept pairs `(A, B)` co-occurring significantly (`PMI(A, B) > 0.5`):
     - Compute **temporal precedence**: `order_score(A -> B)` based on earlier `lecture.order_index` and earlier median `chunk_index` of `A` vs `B`.
     - Compute **asymmetric conditional probability**: `P(A | B) - P(B | A)` (if `B`'s chunks frequently mention `A`, while `A`'s chunks rarely mention `B`, `A` is foundational to `B`).
     - Combine pattern cue + temporal precedence + conditional asymmetry into `prereq_score`; emit `PREREQUISITE_OF` when above threshold (`0.55`).
  3. **Directional DAG Enforcement (Prerequisites Only):** Run cycle detection (DFS / Kahn's algorithm) **exclusively on `PREREQUISITE_OF` edges** where directionality is required for topological remediation; if a cycle exists among prerequisites, remove the lowest-weight edge in the cycle. **Legitimate cyclic semantic relationships (`RELATED_TO`, `CONTRASTS_WITH`, mutual cross-references) are explicitly permitted** and preserved in the Concept Graph.
  4. **Distributional Similarity (`RELATED_TO`):** Compute mean-pooled chunk embedding per concept (`concept_vec`); emit `RELATED_TO` for top-K pairs per concept with cosine similarity `>= 0.58` not already linked by a stronger typed edge.
- **Input:** `Concept[]`, `ConceptMention[]`, `TextChunk[]`, chunk embeddings.
- **Output:** `ConceptEdge[]` with `relation_type`, `weight`, `evidence_chunk_id`, `evidence_text`, `extraction_method`.
- **Evaluation Method:** Precision/Recall on annotated prerequisite & relation pair benchmark; 0 cycles verified on the `PREREQUISITE_OF` subgraph while preserving bidirectional/cyclic `RELATED_TO` and `CONTRASTS_WITH` clusters.
- **Fallback:** TF-IDF concept vector cosine similarity + temporal/PMI ordering when dense embeddings are unavailable.

---

### 5. Dense Embedding & Hybrid Semantic Search

- **Algorithm / Model:**
  - **Dense Encoder:** `SentenceTransformer("BAAI/bge-small-en-v1.5")` (384-d, ~130 MB, CPU-friendly; query prefix `"Represent this sentence for searching relevant passages: "` optional per model card, L2-normalized).
  - **Vector Index:** `FAISS` `IndexFlatIP` (exact inner product on L2-normalized vectors = cosine similarity), persisted per course (`index.faiss`).
  - **Sparse Index:** SQLite `FTS5` BM25 (`porter unicode61` tokenizer) over `heading_path` + `text`.
  - **Fusion (RRF):** Retrieve top `N=30` dense hits and top `N=30` FTS5 BM25 hits; merge via Reciprocal Rank Fusion:
    $$\text{RRF}(c) = \frac{w_d}{60 + \text{rank}_{\text{dense}}(c)} + \frac{w_s}{60 + \text{rank}_{\text{bm25}}(c)}$$
    (`w_d = 1.0`, `w_s = 0.85`). Filterable by `lecture_id`, `modality`, and `concept_id`.
- **Input:** Natural-language query string + optional filters.
- **Output:** Ranked `SearchResult[]` containing `chunk_id`, `score`, `dense_score`, `lexical_score`, highlighted snippet, matched concepts, and exact provenance (`page_number` / `start_time_sec`..`end_time_sec`).
- **Evaluation Method:** Recall@5 and MRR@10 on curated cross-modal query benchmark (queries phrased differently from slide/transcript wording); query latency `< 300 ms`.
- **Fallback:**
  1. If `faiss-cpu` is unavailable → exact NumPy `float32` matrix dot-product (`embeddings.npy @ query_vec`), mathematically identical to `IndexFlatIP`.
  2. If `sentence-transformers` is unavailable/offline → `scikit-learn` `TfidfVectorizer` (1–2 grams) cosine similarity + SQLite `FTS5` BM25 RRF.

---

### 6. Question Generation & Semantic Diagnostic Grading

#### 6A. Source-Grounded Question Generation (`QuestionGenerator`)
- **Algorithm / Model:** Local NLP pipeline (zero paid API calls):
  1. **Definition / Cloze MCQ (`remember` / `understand`):** Select chunks with `is_definition=True` or high concept density; mask the target concept in an explanatory sentence (replacing aliases too so the answer isn't leaked). Choose **3 distractors** from other course concepts with embedding/TF-IDF similarity in `[0.40, 0.85]` (plausible domain neighbors, excluding synonyms/aliases/substrings).
  2. **Relationship Reasoning MCQ / True-False (`understand` / `analyze`):** Convert verified `ConceptEdge` triples (`IS_A`, `PART_OF`, `PREREQUISITE_OF`, `CONTRASTS_WITH`) into relational questions (e.g., *"Which concept is a foundational prerequisite for understanding `<Target>`?"* or True/False with distractor swaps), attaching `evidence_text` as explanation.
  3. **Short-Answer Conceptual Recall (`understand` / `analyze`):** Select key definitional/explanatory chunks (`"Explain the role of <Concept> and how it relates to <RelatedConcept> based on the lecture."`) with `reference_answer` = source explanatory sentences and `rubric_keywords` = top salient noun/verb lemmas from that reference.
  4. **Optional LLM Polishing (Strictly Opt-In):** If user explicitly configures `LECTURELENS_OPTIONAL_LLM=gemini|ollama` with credentials, optionally generate/rephrase higher-order application questions, validated to ensure grounding cosine similarity `>= 0.50` to `source_chunk`.
- **Input:** `course_id`, target mode (`lecture` | `concept` | `weak_gaps`), desired `question_count`.
- **Output:** `Quiz` + `Question[]` linked to `concept_id` and `source_chunk_id`.
- **Evaluation Method:** Distractor validity check (0 alias/duplicate options), source-grounding similarity check, manual readability & answerability audit on generated quizzes.
- **Fallback:** Template + TF-IDF distractor selection works 100% deterministically without `sentence-transformers` or external LLMs.

#### 6B. Automated Response Grading (`ResponseGrader`)
- **Algorithm / Model:**
  - **MCQ / True-False:** Exact option key verification (`score = 1.0` or `0.0`).
  - **Short-Answer Semantic Rubric Scorer:**
    1. `semantic_sim`: Cosine similarity between learner answer and `reference_answer` (via `bge-small-en-v1.5` or TF-IDF fallback), rescaled from `[0.25, 0.85]` → `[0.0, 1.0]`.
    2. `keyword_coverage`: Fraction of `rubric_keywords` (lemmatized match) present in learner answer.
    3. `negation_guard`: Detect polarity mismatch using `spaCy` dependency `neg` markers (`not`, `never`, `without`, `cannot`) on main predicates — penalizes inverted claims (e.g., `"deadlock does not require circular wait"` when reference asserts it does).
    4. Final score: `0.55 * semantic_sim + 0.45 * keyword_coverage` adjusted by `negation_penalty` (`-0.35` if contradicted), marked `is_correct = score >= 0.65`.
- **Input:** `Question` + `learner_answer`.
- **Output:** `score` (`0.0..1.0`), `is_correct`, `grading_detail_json` (`semantic_sim`, `matched_keywords`, `missing_keywords`, `negation_warning`).
- **Evaluation Method:** Pearson/Spearman correlation and MAE against human-graded short-answer test fixtures (including adversarial negation examples).
- **Fallback:** TF-IDF cosine + `NLTK`/regex lemmatized keyword coverage + lexical negation cue check.

---

### 7. Personalized Knowledge Gap Detection & Remediation (`KnowledgeGapEngine`)

> **Scientific Honesty & Validation Caveat:** Mastery scores (`0.0..1.0`) produced by `KnowledgeGapEngine` are **transparent, evidence-based diagnostic estimates** derived from observed quiz responses, exposure logs, and prerequisite graph structure — **not** claims of objectively calibrated psychometric truth. Every classification exposes its underlying evidence and requires empirical validation against real learner cohorts before claiming clinical or academic grading precision.

- **Algorithm / Model:** **Graph-Propagated EWMA Mastery & Root-Cause Attribution**:
  For each `(learner_id, concept_id)`:
  1. **Direct Mastery (`M_direct` ∈ `[0, 1]`):**
     Updated per `QuestionResponse` using difficulty-weighted Exponentially Weighted Moving Average:
     - Base learning rate `α = 0.35 + 0.15 * question.difficulty`.
     - If unassessed: `M_direct = None` (treated neutrally unless exposed).
     - On each response score `s ∈ [0, 1]`: `M_direct ← (1 - α) * M_direct + α * s` (initialized from first response).
     - **Forgetting Decay:** `M_decayed = M_direct * exp(-λ * Δt_days)` with `λ = 0.025/day` (~28-day half-life), bounded above `0.20 * M_direct`.
  2. **Prerequisite Readiness (`R_prereq` ∈ `[0, 1]`):**
     For every incoming edge `(u -> v, type=PREREQUISITE_OF, weight=w)`:
     Aggregate upstream `effective_mastery(u)` weighted by `w` (default `1.0` if no incoming prerequisites; unassessed prerequisites default to `0.5` prior unless `v` was explicitly failed).
  3. **Effective Mastery (`M_eff`):**
     - If assessed: `M_eff = 0.75 * M_decayed + 0.25 * R_prereq` (capped when a critical prerequisite `u` has `M_eff(u) < 0.45`).
     - If unassessed: `M_eff = min(0.55, 0.30 * exposure_score + 0.70 * R_prereq)`.
  4. **Downstream Impact & Gap Severity:**
     - `downstream_count` = number of reachable descendants in the `PREREQUISITE_OF` DAG.
     - `gap_severity = concept.importance_score * (1.0 - M_eff) * (1 + 0.20 * min(downstream_count, 5))` (normalized to `[0, 1]`).
  5. **Transparent Explanation & Root-Cause Attribution:**
     - Generates a human-readable `gap_explanation` and structured `evidence_json` detailing exact missed `question_id`s, response scores, decay elapsed days, and upstream prerequisite weaknesses.
     - When concept `v` has `M_decayed < 0.65` and has upstream ancestor(s) `u` with `M_eff(u) < 0.60` (or unassessed with `v` failing), `u` is attributed in `root_cause_concept_ids` and receives a root-cause priority boost so the learner fixes `u` *before* re-drilling `v`.
  6. **Status Classification:**
     - `UNASSESSED`: `attempts_count == 0` and no failing downstream trigger.
     - `CRITICAL_GAP`: `(M_eff < 0.50 and attempts_count > 0)` OR flagged as root-cause prerequisite of a failed concept.
     - `NEEDS_REVIEW`: `0.50 <= M_eff < 0.75` OR decayed from prior mastery.
     - `MASTERED`: `M_eff >= 0.75` and `attempts_count >= 1`.
  7. **Remediation Study Path & Provenance:**
     Topological sort over weak concepts (`CRITICAL_GAP`, `NEEDS_REVIEW`) ordered upstream → downstream, recommending exact `recommended_chunk_ids` with PDF page numbers, DOCX section/paragraph refs, A/V timestamps, and text offsets.
- **Input:** `AssessmentAttempt` responses, `Concept` importance, `ConceptEdge` (`PREREQUISITE_OF`) DAG, `chunk_exposures`.
- **Output:** Updated `LearnerConceptState[]` (`gap_explanation`, `evidence_json`), ranked `KnowledgeGap[]` with root-cause tags, and ordered `RemediationStep[]` with source provenance links.
- **Evaluation Method:** Synthetic learner simulation suite testing:
  1. Planted-gap recovery (learner fails downstream `B, C` while root `A` is weak → `A` ranked as root cause).
  2. Mastery improvement after correct re-assessment.
  3. Time-decay regression over simulated elapsed days.
- **Fallback:** If a course has too few chunks/concepts to form prerequisite edges, computes direct weighted mastery + importance-ranked gaps with explicit response-based explanations without graph propagation.

---

### 8. Extractive Grounded Summarization & Revision Notes (`NoteSummarizer`)
- **Algorithm / Model:** Provenance-locked extractive summarization (LexRank / TextRank sentence centrality + concept coverage greedy MMR selection) selecting top representative sentences per lecture/weak-concept cluster, stored in `generated_notes` with exact `source_chunk_ids_json`.
- **Input:** `TextChunk[]` for a lecture or target gap concepts.
- **Output:** `GeneratedNote` (`summary` or `revision_note`) where every bullet/paragraph links directly to its originating `chunk_id` (page, paragraph, timestamp, char offsets).
- **Evaluation Method:** ROUGE-L / BERTScore against reference lecture summaries, plus **100% Citation Faithfulness** (every generated bullet resolves to an existing `TextChunk` with entailment/lexical overlap check).
- **Fallback:** Top-ranked TF-IDF + positional lead sentences per section heading when dense embeddings are unavailable.
