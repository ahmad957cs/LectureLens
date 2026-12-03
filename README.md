# LectureLens

**A Multimodal NLP-Based Lecture Understanding and Personalized Knowledge Gap Detection System**

LectureLens ingests heterogeneous university/self-study course materials — lecture videos/audio, PDF slides/textbooks, Word handouts (`.docx`), and plain-text/Markdown transcripts — into a unified, provenance-tracked knowledge workspace. Using local-first, CPU-compatible NLP pipelines, it extracts core concepts, builds a prerequisite-aware concept graph, indexes segments for hybrid semantic search, generates source-grounded diagnostic assessments, and detects root-cause knowledge gaps for each learner.

---

## Core Design Principles

- **Genuine Local-First AI/NLP:** All core pipelines run locally on CPU (with optional CUDA GPU acceleration) using open-source models (`spaCy`, `NLTK`, `scikit-learn`, `Sentence Transformers`, `faster-whisper`, `PyMuPDF`, `FAISS`/NumPy) — zero mandatory paid API keys and zero hardcoded/mocked AI outputs.
- **Full Source Provenance:** Every extracted concept, relationship edge, quiz question, and study recommendation links back to exact source coordinates (file, page number/section path, character offsets, or audio/video timestamps).
- **Lazy & Modular Execution:** Heavy ML models (`faster-whisper`, embedding encoders) load only on demand and unload or stay cached cleanly behind service interfaces with deterministic fallbacks.
- **Phased & Tested:** Built in 6 independently testable phases with automated `pytest` and `Vitest` verification after every phase.

---

## Current Status — Phase 1 (Foundation Complete, Pending Phase 2 Approval)

- **Backend (`backend/`):** Flask application factory, SQLite (`WAL` + `FTS5`), 17 SQLAlchemy 2.x models, Alembic batch migrations, `/api/health`, `/api/capabilities`, `/api/courses`, `/api/courses/:id/lectures`, and `/api/learners`.
- **Frontend (`frontend/`):** React 18 + Vite + TypeScript + Tailwind CSS shell with Courses & Lectures CRUD workspace and live System & Capabilities view.

---

## Quick Start (Windows 10)

### 1. Backend Setup & Run
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```
The backend initializes `backend/data/lecturelens.db` automatically via Alembic migrations (`alembic upgrade head` via app startup) and serves on `http://127.0.0.1:5000`.

### 2. Frontend Setup & Run (Development)
```powershell
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5173` (Vite proxies `/api/*` requests to `http://127.0.0.1:5000`).

### 3. Production Build (Single-Server Mode via Waitress)
```powershell
cd frontend
npm run build
cd ..\backend
.\.venv\Scripts\python.exe run.py
```
When `frontend/dist/` exists, Waitress/Flask serves both the REST API and the compiled SPA on `http://127.0.0.1:5000`.

### 4. Running Tests
```powershell
# Backend tests
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend tests & build
cd ..\frontend
npm test -- --run
npm run build
```

---

## Architecture Documentation

| Document | Purpose |
| --- | --- |
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | Current phase status, environment snapshot, risks, and verification log |
| [docs/PROJECT_REQUIREMENTS.md](docs/PROJECT_REQUIREMENTS.md) | Functional & non-functional requirements, user workflows, and scope boundaries |
| [docs/SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md) | Frontend, backend, job execution, lazy model registry, provenance, and Windows deployment |
| [docs/DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) | SQLite (WAL + FTS5) + SQLAlchemy schema, indexes, and vector index synchronization |
| [docs/AI_NLP_PIPELINE.md](docs/AI_NLP_PIPELINE.md) | Exact models/algorithms, inputs/outputs, evaluation metrics, and fallbacks per AI feature |
| [docs/IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md) | 6-phase incremental build plan with deliverables and exit criteria |
| [docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md) | Unit, integration, frontend, NLP evaluation, and performance testing strategy |

---

## Planned Repository Structure

```text
LectureLens/
├── PROJECT_STATUS.md
├── README.md
├── docs/                           # Architecture, DB, NLP, roadmap, and test specs
├── backend/                        # Python Flask REST API & NLP services (Phase 1+)
│   ├── app/
│   │   ├── api/                    # REST blueprints (courses, materials, graph, search, quiz, gaps)
│   │   ├── models/                 # SQLAlchemy ORM models
│   │   ├── services/
│   │   │   ├── ingestion/          # PDF, DOCX, TXT/SRT, Audio/Video + optional OCR
│   │   │   ├── nlp/                # Chunking, concept mining, relations, search, QG, gap engine
│   │   │   └── model_registry.py   # Thread-safe lazy model loader & device detection
│   │   └── workers/                # Background SQLite-backed job runner
│   ├── tests/                      # pytest unit, integration, and NLP evaluation tests
│   └── requirements.txt
└── frontend/                       # React + Vite + TypeScript + Tailwind CSS (Phase 1+)
    ├── src/
    │   ├── api/                    # Typed REST client
    │   ├── components/             # Layout, graph viewer, provenance drawer, quiz, charts
    │   ├── pages/                  # Courses, Lecture Workspace, Search, Assessment, Gap Dashboard
    │   └── test/                   # Vitest + React Testing Library specs
    └── package.json
```

---

## Target Local Environment

- **OS:** Windows 10 (64-bit)
- **Python:** 3.12.6
- **Node.js / npm:** 24.15.0 / 11.12.1
- **Hardware Baseline:** CPU-only capable (8–16 GB RAM recommended); optional CUDA GPU acceleration when available.

> **Current State:** Phase 1 (Foundation, Backend Core, DB Schema & Frontend Shell) is implemented and verified. Proceeding to Phase 2 awaits user approval.
