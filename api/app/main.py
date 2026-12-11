import json
import queue
import threading
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

import httpx
import psycopg
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .config import settings
from .images import ImageReader
from .ollama import OllamaClient
from .rag import RagService
from .reports import ReportService
from .store import Hit, PgVectorStore
from .users import User, authenticate, create_token, load_users, user_from_token

app = FastAPI(title="Knowledge Assistant API", version="1.2.0")

LLM_DOWN = "Language model is not reachable. Is Ollama running?"


# ---------- dependencies ----------


@lru_cache
def get_client() -> OllamaClient:
    return OllamaClient(settings.ollama_url, settings.llm_model, settings.embed_model, settings.vision_model)


def get_image_reader(client: OllamaClient = Depends(get_client)) -> ImageReader:
    vision = client if settings.vision_model else None
    return ImageReader(settings.ocr_enabled, settings.ocr_languages, vision)


@lru_cache
def _store() -> PgVectorStore:
    # the vector size follows the embedding model, so switching models cannot break the table
    dim = settings.embed_dim or len(get_client().embed(["dimension probe"])[0])
    store = PgVectorStore(settings.database_url, dim)
    store.init()
    return store


def get_service(
    client: OllamaClient = Depends(get_client), reader: ImageReader = Depends(get_image_reader)
) -> RagService:
    return RagService(_store(), client, settings.top_k, settings.min_score, reader, settings.embed_model)


def get_report_service(
    client: OllamaClient = Depends(get_client), reader: ImageReader = Depends(get_image_reader)
) -> ReportService:
    return ReportService(client, reader)


def get_users() -> dict[str, User]:
    return load_users(settings.users_file)


def get_user(authorization: str | None = Header(default=None), users: dict[str, User] = Depends(get_users)) -> User:
    """Every endpoint except /health, /config and /login needs a valid 'Authorization: Bearer <token>'."""
    token = (authorization or "").removeprefix("Bearer ").strip()
    user = user_from_token(token, settings.jwt_secret, users) if token else None
    if user is None:
        raise HTTPException(status_code=401, detail="Please sign in", headers={"WWW-Authenticate": "Bearer"})
    return user


# ---------- models ----------


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    id: str
    name: str
    department: str
    roles: list[str]


class LoginResponse(BaseModel):
    token: str
    user: UserOut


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


class Document(BaseModel):
    source: str
    access: str
    chunks: int
    has_images: bool


class Chart(BaseModel):
    title: str
    png: str  # base64


class ReportOut(BaseModel):
    title: str
    markdown: str
    charts: list[Chart]
    warnings: list[str]
    divisions: list[str]


def _user_out(user: User) -> UserOut:
    return UserOut(id=user.id, name=user.name, department=user.department, roles=list(user.roles))


def _sources(hits: list[Hit]) -> list[Source]:
    return [
        Source(source=h.source, page=h.page, score=round(h.score, 3), excerpt=h.content[:300], kind=h.kind, access=h.access)
        for h in hits
    ]


def _question(request: AskRequest) -> str:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be empty")
    return question


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


# ---------- public endpoints ----------


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/config")
def config() -> dict:
    """Name, example questions and login hint of the active dataset (datasets/<name>/app.json)."""
    file = Path(settings.app_file)
    data = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    return {"name": data.get("name", "Knowledge Assistant"), "examples": data.get("examples", {}), "login_hint": data.get("login_hint", {})}


@app.post("/login", response_model=LoginResponse)
def login(request: LoginRequest, users: dict[str, User] = Depends(get_users)):
    user = authenticate(users, request.username, request.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Wrong username or password")
    return LoginResponse(token=create_token(user, settings.jwt_secret, settings.token_hours), user=_user_out(user))


# ---------- signed-in endpoints ----------


@app.get("/me", response_model=UserOut)
def me(user: User = Depends(get_user)):
    return _user_out(user)


@app.get("/stats", response_model=Stats)
def stats(service: RagService = Depends(get_service), user: User = Depends(get_user)):
    return service.store.stats(user.allowed_groups())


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
    question = _question(request)
    try:
        answer = service.ask(question, user.allowed_groups())
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=LLM_DOWN) from e
    return AskResponse(answer=answer.text, sources=_sources(answer.hits))


@app.post("/ask/stream")
def ask_stream(request: AskRequest, service: RagService = Depends(get_service), user: User = Depends(get_user)):
    """Server-sent events: {"type": "token", "text"}… then {"type": "done", "answer", "sources"} or {"type": "error"}."""
    question = _question(request)

    def events() -> Iterator[str]:
        try:
            for event in service.ask_stream(question, user.allowed_groups()):
                if event["type"] == "done":
                    sources = [s.model_dump() for s in _sources(event["hits"])]
                    yield _sse({"type": "done", "answer": event["answer"], "sources": sources})
                else:
                    yield _sse(event)
        except httpx.HTTPError:
            yield _sse({"type": "error", "detail": LLM_DOWN})

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def _read_uploads(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    limit = settings.max_upload_mb * 1024 * 1024
    uploads = []
    for upload in files:
        data = await upload.read()
        if len(data) > limit:
            raise HTTPException(status_code=413, detail=f"{upload.filename} is larger than {settings.max_upload_mb} MB")
        uploads.append((upload.filename or "upload", data))
    return uploads


@app.post("/reports", response_model=ReportOut)
async def create_report(
    files: list[UploadFile] = File(...),
    title: str = Form(""),
    language: str = Form("de"),
    service: ReportService = Depends(get_report_service),
    user: User = Depends(get_user),
):
    uploads = await _read_uploads(files)
    try:
        # building a report takes minutes of model calls; keep the event loop free
        report = await run_in_threadpool(service.build, uploads, title, language)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=LLM_DOWN) from e
    return ReportOut(**report.__dict__)


@app.post("/reports/stream")
async def create_report_stream(
    files: list[UploadFile] = File(...),
    title: str = Form(""),
    language: str = Form("de"),
    service: ReportService = Depends(get_report_service),
    user: User = Depends(get_user),
):
    """Like /reports, but sends progress events while the report is built, then the report itself."""
    uploads = await _read_uploads(files)
    updates: queue.Queue = queue.Queue()

    def work():
        try:
            report = service.build(uploads, title, language, progress=lambda e: updates.put({"type": "progress", **e}))
            updates.put({"type": "done", "report": ReportOut(**report.__dict__).model_dump()})
        except ValueError as e:
            updates.put({"type": "error", "detail": str(e)})
        except httpx.HTTPError:
            updates.put({"type": "error", "detail": LLM_DOWN})
        except Exception as e:  # noqa: BLE001 - the client must always get an end event
            updates.put({"type": "error", "detail": f"Report failed: {e}"})

    threading.Thread(target=work, daemon=True).start()

    def events() -> Iterator[str]:
        while True:
            event = updates.get()
            yield _sse(event)
            if event["type"] in ("done", "error"):
                return

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.exception_handler(httpx.HTTPError)
def model_unavailable(_, __):
    return JSONResponse(status_code=502, content={"detail": LLM_DOWN})


@app.exception_handler(psycopg.OperationalError)
def database_unavailable(_, __):
    return JSONResponse(status_code=503, content={"detail": "Database is not reachable"})
