from functools import lru_cache

import httpx
import psycopg
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .config import settings
from .images import ImageReader
from .ollama import OllamaClient
from .rag import RagService
from .reports import ReportService
from .store import PgVectorStore
from .users import GUEST, User, load_users

app = FastAPI(title="Knowledge Assistant API", version="1.1.0")


@lru_cache
def get_client() -> OllamaClient:
    return OllamaClient(settings.ollama_url, settings.llm_model, settings.embed_model, settings.vision_model)


def get_image_reader(client: OllamaClient = Depends(get_client)) -> ImageReader:
    vision = client if settings.vision_model else None
    return ImageReader(settings.ocr_enabled, settings.ocr_languages, vision)


@lru_cache
def _store() -> PgVectorStore:
    store = PgVectorStore(settings.database_url, settings.embed_dim)
    store.init()
    return store


def get_service(
    client: OllamaClient = Depends(get_client), reader: ImageReader = Depends(get_image_reader)
) -> RagService:
    return RagService(_store(), client, settings.top_k, settings.min_score, reader)


def get_report_service(
    client: OllamaClient = Depends(get_client), reader: ImageReader = Depends(get_image_reader)
) -> ReportService:
    return ReportService(client, reader)


def get_users() -> dict[str, User]:
    return load_users(settings.users_file)


def get_user(x_user: str | None = Header(default=None), users: dict[str, User] = Depends(get_users)) -> User:
    """Demo authentication: the web app sends the selected user id. In production this comes from SSO."""
    if not x_user:
        return GUEST
    if x_user not in users:
        raise HTTPException(status_code=401, detail=f"Unknown user '{x_user}'")
    return users[x_user]


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class Source(BaseModel):
    source: str
    page: int | None
    score: float
    excerpt: str
    kind: str
    access: str


class AskResponse(BaseModel):
    answer: str
    sources: list[Source]


class Stats(BaseModel):
    documents: int
    chunks: int


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


class UserOut(BaseModel):
    id: str
    name: str
    department: str
    roles: list[str]


@app.get("/users", response_model=list[UserOut])
def users(all_users: dict[str, User] = Depends(get_users)):
    """Demo login list. A real deployment would not expose this."""
    return [UserOut(id=u.id, name=u.name, department=u.department, roles=list(u.roles)) for u in all_users.values()]


@app.get("/stats", response_model=Stats)
def stats(service: RagService = Depends(get_service), user: User = Depends(get_user)):
    return service.store.stats(user.allowed_groups())


class Document(BaseModel):
    source: str
    access: str
    chunks: int
    has_images: bool


@app.get("/documents", response_model=list[Document])
def documents(service: RagService = Depends(get_service), user: User = Depends(get_user)):
    return service.store.documents(user.allowed_groups())


@app.post("/ingest", response_model=Stats)
def ingest(service: RagService = Depends(get_service), user: User = Depends(get_user)):
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Only administrators can re-index documents")
    try:
        return service.ingest(settings.docs_dir)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail="Embedding model is not reachable. Is Ollama running?") from e


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest, service: RagService = Depends(get_service), user: User = Depends(get_user)):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be empty")
    try:
        answer = service.ask(question, user.allowed_groups())
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail="Language model is not reachable. Is Ollama running?") from e
    return AskResponse(
        answer=answer.text,
        sources=[
            Source(
                source=h.source,
                page=h.page,
                score=round(h.score, 3),
                excerpt=h.content[:300],
                kind=h.kind,
                access=h.access,
            )
            for h in answer.hits
        ],
    )


class Chart(BaseModel):
    title: str
    png: str  # base64


class ReportOut(BaseModel):
    title: str
    markdown: str
    charts: list[Chart]
    warnings: list[str]
    divisions: list[str]


@app.post("/reports", response_model=ReportOut)
async def create_report(
    files: list[UploadFile] = File(...),
    title: str = Form(""),
    language: str = Form("de"),
    service: ReportService = Depends(get_report_service),
    user: User = Depends(get_user),
):
    limit = settings.max_upload_mb * 1024 * 1024
    uploads = []
    for upload in files:
        data = await upload.read()
        if len(data) > limit:
            raise HTTPException(status_code=413, detail=f"{upload.filename} is larger than {settings.max_upload_mb} MB")
        uploads.append((upload.filename or "upload", data))
    try:
        # building a report takes minutes of model calls; keep the event loop free
        report = await run_in_threadpool(service.build, uploads, title, language)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail="Language model is not reachable. Is Ollama running?") from e
    return ReportOut(**report.__dict__)


@app.exception_handler(psycopg.OperationalError)
def database_unavailable(_, __):
    return JSONResponse(status_code=503, content={"detail": "Database is not reachable"})
