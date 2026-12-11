import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "postgresql://rag:rag@localhost:5432/rag")
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    llm_model: str = os.getenv("LLM_MODEL", "qwen2.5:7b")
    embed_model: str = os.getenv("EMBED_MODEL", "nomic-embed-text")
    # Optional: a vision model (e.g. qwen2.5vl:3b) describes charts and photos. Empty = OCR only.
    vision_model: str = os.getenv("VISION_MODEL", "")
    ocr_enabled: bool = os.getenv("OCR_ENABLED", "true").lower() == "true"
    ocr_languages: str = os.getenv("OCR_LANGUAGES", "deu+eng")
    embed_dim: int = int(os.getenv("EMBED_DIM", "768"))
    docs_dir: str = os.getenv("DOCS_DIR", "../data/docs")
    users_file: str = os.getenv("USERS_FILE", "../data/users.json")
    top_k: int = int(os.getenv("TOP_K", "4"))
    # Passages less similar than this are not sent to the model or shown as sources.
    min_score: float = float(os.getenv("MIN_SCORE", "0.4"))
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "20"))


settings = Settings()
