import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path


def _data_dir() -> str:
    # one folder per dataset: docs/, users.json, app.json (see datasets/)
    return os.getenv("DATA_DIR", str(Path(__file__).resolve().parents[2] / "datasets" / "nordlicht"))


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "postgresql://rag:rag@localhost:5432/rag")
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    llm_model: str = os.getenv("LLM_MODEL", "qwen2.5:7b")
    # bge-m3 is multilingual (German, English, Indonesian); nomic-embed-text is mainly English
    embed_model: str = os.getenv("EMBED_MODEL", "bge-m3")
    # vector size; detected from the embedding model when not set
    embed_dim: int | None = int(os.environ["EMBED_DIM"]) if os.getenv("EMBED_DIM") else None
    # Optional: a vision model (e.g. qwen2.5vl:3b) describes charts and photos. Empty = OCR only.
    vision_model: str = os.getenv("VISION_MODEL", "")
    ocr_enabled: bool = os.getenv("OCR_ENABLED", "true").lower() == "true"
    ocr_languages: str = os.getenv("OCR_LANGUAGES", "deu+eng+ind")
    data_dir: str = field(default_factory=_data_dir)
    top_k: int = int(os.getenv("TOP_K", "4"))
    # Passages less similar than this are not sent to the model or shown as sources.
    min_score: float = float(os.getenv("MIN_SCORE", "0.4"))
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "20"))
    # Signs login tokens. Without JWT_SECRET a random one is used, so logins end with every restart.
    jwt_secret: str = os.getenv("JWT_SECRET") or secrets.token_urlsafe(32)
    token_hours: int = int(os.getenv("TOKEN_HOURS", "12"))

    @property
    def docs_dir(self) -> str:
        return str(Path(self.data_dir) / "docs")

    @property
    def users_file(self) -> str:
        return str(Path(self.data_dir) / "users.json")

    @property
    def app_file(self) -> str:
        return str(Path(self.data_dir) / "app.json")


settings = Settings()
