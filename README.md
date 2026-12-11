# Knowledge Assistant: RAG chatbot and report generator for internal documents

A self-hosted assistant for company documents. Everything runs locally with open-source models, so no data leaves the machine.

- **Chat with documents** (PDF, Markdown, text, images) in German, English or Indonesian, with the document and page behind every answer. Answers stream in word by word.
- **Scanned pages and charts are searchable:** Tesseract OCR reads scans, and a local vision model describes charts and photos inside PDFs.
- **Login and role-based access:** hashed passwords and signed tokens; HR documents only for HR, finance documents only for finance. Answers never use documents the user may not read.
- **Reports from Excel, CSV and PDF:** upload one file per division and get a management report with key-figure tables and charts, with live progress. The numbers are calculated in Python, not by the language model, and a number check flags any figure in the text that is not in the source data.
- **Measured quality:** each dataset ships a question set; `python -m app.evaluate` reports retrieval hit rate, MRR, answer accuracy and access leaks.

![UI preview](docs/screenshot.png)

## Architecture

```mermaid
flowchart LR
    U[User] -->|login| W[React UI<br/>nginx]
    W -->|/api + Bearer token| A[FastAPI]
    A -->|embed, chat stream, describe images| O[Ollama<br/>bge-m3, qwen2.5, qwen2.5vl]
    A -->|similarity search<br/>filtered by role| P[(Postgres + pgvector)]
    D[datasets/&lt;name&gt;/docs<br/>PDF, MD, TXT, PNG] -->|ingest: text, OCR, vision| A
    X[Excel / CSV / PDF upload] -->|pandas + LLM| R[Report]
    A --- R
```

**Ingest:** PDFs are read page by page. A page with almost no text is treated as a scan: it is rendered and read with Tesseract (German, English, Indonesian). With a vision model configured, scanned pages, image files and charts embedded in PDFs are also described in words. Text is split into overlapping ~800-character chunks, embedded with the multilingual `bge-m3` and stored in pgvector together with its type (`text`, `ocr`, `vision`) and access group. The vector size follows the embedding model; switching models drops the old index instead of failing.

**Ask:** the question is embedded and the 4 most similar chunks *that the user may read* are retrieved. The model answers only from those passages, in the language of the question, and cites them as [1], [2]. If the answer isn't in the documents it says so; the internal "no answer" marker is held back while streaming so it never flashes on screen.

**Reports:** files are grouped by division (`sales.xlsx` and `sales_report.pdf` belong together). For tables, pandas finds the time column (Monat, month, bulan …) and computes totals, averages, minimum and maximum with their period, the change from first to last period (in percentage points for rates) and target vs. actual (Soll/Ist, target/actual, target/realisasi). PDFs are summarized in steps (map-reduce), so long documents fit a small model. The model writes only the text; tables, charts and the number check are code.

| Layer | Tech |
|---|---|
| Frontend | React 18, Vite, nginx; UI in English, German, Indonesian |
| Backend | Python 3.12, FastAPI, Pydantic, pandas, matplotlib, PyJWT |
| AI | Ollama (local LLM, multilingual embeddings, vision), Tesseract OCR |
| Data | PostgreSQL 16 + pgvector |
| Ops | Docker Compose, GitHub Actions |
| Testing | pytest (unit, API, auth, streaming, OCR, pgvector integration), Playwright (E2E), evaluation harness |

## Quick start

Requirements: Docker with Compose. About 10 GB of disk space for the models (3 GB of it is the optional vision model). A 6 GB GPU such as a GTX 1660 Super runs `qwen2.5:7b`; Ollama swaps the models in and out as needed.

```bash
cp .env.example .env      # pick DATASET=nordlicht or DATASET=peternakan, set JWT_SECRET
docker compose up -d --build
docker compose logs -f ollama-pull   # wait until all models are downloaded (first start only)
```

Open http://localhost:8080 and sign in. Admins click **Re-index** once. The API docs (Swagger) are at http://localhost:8000/docs.

**Upgrading from v1.1:** remove `EMBED_MODEL=nomic-embed-text` from your `.env` (or set it to `bge-m3`), run `docker compose up -d --build`, then re-index as admin.

## Datasets

Each dataset is a folder in `datasets/` and is selected with `DATASET` in `.env`:

```
datasets/<name>/
  docs/            documents; files in docs/<group>/ only for users with the role <group>
  users.json       accounts with PBKDF2 password hashes and roles ("admin" sees everything)
  app.json         display name, example questions per language, login hint
  eval.yaml        question set for the evaluation
  samples/         files to try the report feature
```

| Dataset | Content | Demo accounts (password `demo`) |
|---|---|---|
| `nordlicht` | Fictional optics company, German/English: data sheet, IT FAQ, incoming goods inspection, salary bands (HR), scanned supplier rating and chart PDF (QA) | `lena` (admin), `anna` (HR), `max` (QA), `gast` |
| `peternakan` | Fictional duck hatchery and lovebird breeder, Indonesian: price list, customer FAQ, hatching SOP and hatch-rate chart, lovebird care and shipping, scanned feed invoice (finance). See [its README](datasets/peternakan/README.md). | `admin`, `kandang` (ducks), `toko` (lovebirds), `keuangan` (finance) |

**Your own data:** copy a dataset folder, replace the documents, create password hashes with `docker compose exec api python -m app.users "new password"`, adjust `app.json` and `eval.yaml`, set `DATASET=<name>` and re-index.

### Try the features (nordlicht)

| Feature | How to try it |
|---|---|
| Chat | *"Wie läuft die Wareneingangsprüfung ab?"* |
| OCR on a scan | As `max`: *"Wie viele Reklamationen hatte Optikwerk?"* (source marked **OCR**) |
| Chart in a PDF | As `max`: *"Wie hoch war die Ausschussquote im April?"* (source marked **Image**, needs the vision model) |
| Access control | As `anna`: *"Was verdient ein Senior Engineer?"*, then the same as `max` or `gast` |
| Report | **Create report**, then drop all files from `datasets/nordlicht/samples/bericht/` |

## Measuring answer quality

```bash
docker compose exec api python -m app.evaluate --retrieval-only          # fast, no LLM calls
docker compose exec api python -m app.evaluate --out /tmp/eval.md        # with answers
docker compose exec api python -m app.evaluate --embed-model nomic-embed-text --retrieval-only   # compare embeddings
```

The documents are indexed into a fresh in-memory store, so the run does not touch the database. Per question it records whether an expected source was retrieved (hit rate, MRR), whether the answer contains an expected phrase or correctly says "not found", and whether any passage leaked from a group the user may not read. `--min-hit-rate 0.8` makes the command fail below 80 %, e.g. as a quality gate after changing chunking or models. Questions whose answer is only in a chart need `VISION_MODEL`.

## Settings (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `DATASET` | `nordlicht` | Folder in `datasets/` |
| `LLM_MODEL` | `qwen2.5:7b` | Chat and report model. `qwen2.5:3b` is faster without a GPU. |
| `EMBED_MODEL` | `bge-m3` | Embedding model; `nomic-embed-text` is smaller but mainly English. |
| `VISION_MODEL` | `qwen2.5vl:3b` | Describes charts and photos. Set it empty for OCR only. |
| `JWT_SECRET` | random per start | Signs login tokens. Set a long random value so logins survive restarts. |
| `MIN_SCORE` | `0.4` | Passages with lower similarity are ignored. |
| `OLLAMA_URL` | Ollama container | e.g. `http://host.docker.internal:11434` for Ollama installed natively on a Mac. |

With an NVIDIA GPU, uncomment the `deploy` block in `docker-compose.yml`.

## Login and access

Passwords are stored as PBKDF2-SHA256 hashes in `users.json`. `POST /login` returns a signed token (JWT, 12 hours) that the web app sends as `Authorization: Bearer …`; roles are read from `users.json` on every request, so a changed role applies at once. The access filter runs inside the vector search, the document list and the statistics. In a company the login would be replaced by single sign-on (e.g. Microsoft Entra ID via OIDC) with roles from its groups; the filter stays the same.

## API

| Method | Path | Description |
|---|---|---|
| `POST` | `/login` | `{"username", "password"}` → `{"token", "user"}` |
| `GET` | `/me` | The signed-in user |
| `POST` | `/ask/stream` | Server-sent events: `token` … then `done` with `answer` and `sources`, or `error` |
| `POST` | `/ask` | Same answer as one JSON response |
| `POST` | `/reports/stream` | multipart `files[]`, `title`, `language` (`de`/`en`/`id`): `progress` events, then `done` with the report |
| `POST` | `/reports` | Same report as one JSON response |
| `POST` | `/ingest` | Re-index the dataset (admins only) |
| `GET` | `/documents`, `/stats` | Documents and chunks the user may read |
| `GET` | `/config` | Dataset name, example questions, login hint (public) |
| `GET` | `/health` | Liveness check (public) |

Errors: `401` without a valid token, `403` for missing rights, `502` if Ollama is unreachable, `503` if the database is down.

## Tests

```bash
# Backend: unit, API, auth, streaming, access, OCR, report and evaluation tests (fake LLM, in-memory store)
cd api && pip install -r requirements-dev.txt && pytest

# pgvector integration tests (run automatically in CI)
TEST_DATABASE_URL=postgresql://rag:rag@localhost:5432/rag pytest tests/test_pgvector_store.py

# Frontend: Playwright E2E with a mocked API (login, streaming, languages, reports)
cd web && npm ci && npx playwright install chromium && npm run test:e2e
```

CI runs everything plus a Docker build on every push.

## Local development without Docker for the app

```bash
docker compose up -d db ollama ollama-pull
cd api && pip install -r requirements-dev.txt && DATA_DIR=../datasets/peternakan uvicorn app.main:app --reload   # needs tesseract
cd web && npm install && npm run dev        # http://localhost:5173
```

## Limits and next steps

- OCR quality depends on the scan; tables in poor scans can lose digits. The vision model helps, and its description is stored next to the OCR text.
- The number check catches invented figures but not wrong interpretations, so reports are marked for review.
- Answer accuracy in the evaluation is a phrase match, not a semantic judgment.
- Next: hybrid search (BM25 + vectors) with re-ranking, incremental ingest and upload from the UI, feedback buttons, SSO.
