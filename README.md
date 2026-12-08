# Knowledge Assistant: RAG chatbot for internal documents

A self-hosted chatbot that answers questions about company documents (PDF, Markdown, text) and shows **which document and page each answer came from**. Everything runs locally with open-source models, so no data leaves the machine.

![UI preview](docs/screenshot.png)

## Architecture

```mermaid
flowchart LR
    U[User] --> W[React UI<br/>nginx]
    W -->|/api| A[FastAPI]
    A -->|embed + chat| O[Ollama<br/>nomic-embed-text, qwen2.5]
    A -->|similarity search| P[(Postgres + pgvector)]
    D[data/docs<br/>PDF / MD / TXT] -->|ingest| A
```

**Ingest:** documents are read (PDFs page by page), split into overlapping ~800-character chunks, embedded with `nomic-embed-text` and stored in pgvector.

**Ask:** the question is embedded, the 4 most similar chunks are retrieved by cosine similarity, and the LLM answers *only* from those passages, citing them as [1], [2]. If the answer isn't in the documents, it says so.

| Layer | Tech |
|---|---|
| Frontend | React 18, Vite, nginx |
| Backend | Python 3.12, FastAPI, Pydantic |
| AI | Ollama (local LLM + embeddings) |
| Data | PostgreSQL 16 + pgvector |
| Ops | Docker Compose, GitHub Actions |
| Testing | pytest (unit + API + pgvector integration), Playwright (E2E) |

## Quick start

Requirements: Docker with Compose. Around 6 GB of disk space for the models.

```bash
cp .env.example .env
docker compose up -d --build
docker compose logs -f ollama-pull   # wait until both models are downloaded (first start only)
```

Open http://localhost:8080, click **Re-index**, and ask a question, for example *"Wie läuft die Wareneingangsprüfung ab?"*

The API docs (Swagger) are at http://localhost:8000/docs.

**Your own documents:** drop PDFs, `.md` or `.txt` files into `data/docs/` and click **Re-index**. The included documents describe *Nordlicht Optics*, a fictional company created for this demo.

**Speed:** with an NVIDIA GPU, uncomment the `deploy` block in `docker-compose.yml`. On a Mac, install Ollama natively (it uses the Apple GPU) and set `OLLAMA_URL=http://host.docker.internal:11434` in `.env`. Without a GPU, `LLM_MODEL=qwen2.5:3b` is noticeably faster.

## API

| Method | Path | Description |
|---|---|---|
| `POST` | `/ask` | `{"question": "..."}` → `{"answer", "sources": [{source, page, score, excerpt}]}` |
| `POST` | `/ingest` | Re-index everything in `data/docs` (replaces the old index) |
| `GET` | `/documents` | Indexed files with their number of chunks |
| `GET` | `/stats` | Number of indexed documents and chunks |
| `GET` | `/health` | Liveness check |

The API returns `502` if Ollama is unreachable and `503` if the database is down, so the UI can show a clear message.

## Tests

```bash
# Backend: unit + API tests (fake LLM, in-memory store, no Docker needed)
cd api && pip install -r requirements-dev.txt && pytest

# pgvector integration test (runs automatically in CI)
TEST_DATABASE_URL=postgresql://rag:rag@localhost:5432/rag pytest tests/test_pgvector_store.py

# Frontend: Playwright E2E with a mocked API
cd web && npm ci && npx playwright install chromium && npm run test:e2e
```

The backend tests replace Ollama with a deterministic fake (hashed bag-of-words embeddings), so retrieval logic, prompt building and error handling can be tested quickly without a GPU. CI runs all of this plus a Docker build on every push.

## Local development without Docker for the app

```bash
docker compose up -d db ollama ollama-pull
cd api && pip install -r requirements-dev.txt && DOCS_DIR=../data/docs uvicorn app.main:app --reload
cd web && npm install && npm run dev        # http://localhost:5173
```

## Possible next steps

- Streaming answers (token by token)
- Hybrid search (BM25 + vectors) and re-ranking
- Incremental ingest instead of full re-index
- Evaluation set with expected answers to measure retrieval quality
- Kubernetes manifests and authentication (SSO)
