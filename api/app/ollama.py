"""Thin client for a local Ollama server (embeddings + chat)."""
import httpx


class OllamaClient:
    def __init__(self, base_url: str, llm_model: str, embed_model: str, timeout: float = 300):
        self.llm_model = llm_model
        self.embed_model = embed_model
        self.http = httpx.Client(base_url=base_url, timeout=timeout)

    def embed(self, texts: list[str]) -> list[list[float]]:
        response = self.http.post("/api/embed", json={"model": self.embed_model, "input": texts})
        response.raise_for_status()
        return response.json()["embeddings"]

    def chat(self, messages: list[dict]) -> str:
        response = self.http.post(
            "/api/chat",
            json={
                "model": self.llm_model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": 0.1},
            },
        )
        response.raise_for_status()
        return response.json()["message"]["content"]
