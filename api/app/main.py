from functools import lru_cache

import httpx
import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .config import settings
from .ollama import OllamaClient
from .rag import RagService
from .store import PgVectorStore

app = FastAPI(title="Knowledge Assistant API", version="1.0.0")


@lru_cache
def get_service() -> RagService:
    store = PgVectorStore(settings.database_url, settings.embed_dim)
    store.init()
    client = OllamaClient(settings.ollama_url, settings.llm_model, settings.embed_model)
    return RagService(store, client, settings.top_k, settings.min_score)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class Source(BaseModel):
    source: str
    page: int | None
    score: float
    excerpt: str


class AskResponse(BaseModel):
    answer: str
    sources: list[Source]


class Stats(BaseModel):
    documents: int
    chunks: int


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/stats", response_model=Stats)
def stats(service: RagService = Depends(get_service)):
    return service.store.stats()


class Document(BaseModel):
    source: str
    chunks: int


@app.get("/documents", response_model=list[Document])
def documents(service: RagService = Depends(get_service)):
    return service.store.documents()


@app.post("/ingest", response_model=Stats)
def ingest(service: RagService = Depends(get_service)):
    try:
        return service.ingest(settings.docs_dir)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail="Embedding model is not reachable. Is Ollama running?") from e


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest, service: RagService = Depends(get_service)):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be empty")
    try:
        answer = service.ask(question)
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail="Language model is not reachable. Is Ollama running?") from e
    return AskResponse(
        answer=answer.text,
        sources=[
            Source(source=h.source, page=h.page, score=round(h.score, 3), excerpt=h.content[:300])
            for h in answer.hits
        ],
    )


@app.exception_handler(psycopg.OperationalError)
def database_unavailable(_, __):
    return JSONResponse(status_code=503, content={"detail": "Database is not reachable"})
