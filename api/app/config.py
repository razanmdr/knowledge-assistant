import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "postgresql://rag:rag@localhost:5432/rag")
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    llm_model: str = os.getenv("LLM_MODEL", "qwen2.5:7b")
    embed_model: str = os.getenv("EMBED_MODEL", "nomic-embed-text")
    embed_dim: int = int(os.getenv("EMBED_DIM", "768"))
    docs_dir: str = os.getenv("DOCS_DIR", "../data/docs")
    top_k: int = int(os.getenv("TOP_K", "4"))
    # Passages less similar than this are not sent to the model or shown as sources.
    min_score: float = float(os.getenv("MIN_SCORE", "0.4"))


settings = Settings()
