"""Thin client for a local Ollama server (embeddings, chat and image description)."""
import base64

import httpx


class OllamaClient:
    def __init__(
        self,
        base_url: str,
        llm_model: str,
        embed_model: str,
        vision_model: str = "",
        timeout: float = 600,
        num_ctx: int = 8192,
    ):
        self.llm_model = llm_model
        self.embed_model = embed_model
        self.vision_model = vision_model
        self.num_ctx = num_ctx  # Ollama's default context is small; reports need more room
        self.http = httpx.Client(base_url=base_url, timeout=timeout)

    def embed(self, texts: list[str]) -> list[list[float]]:
        response = self.http.post("/api/embed", json={"model": self.embed_model, "input": texts})
        response.raise_for_status()
        return response.json()["embeddings"]

    def chat(self, messages: list[dict], model: str | None = None) -> str:
        response = self.http.post(
            "/api/chat",
            json={
                "model": model or self.llm_model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": 0.1, "num_ctx": self.num_ctx},
            },
        )
        response.raise_for_status()
        return response.json()["message"]["content"]

    def describe_image(self, png: bytes, prompt: str) -> str:
        if not self.vision_model:
            raise RuntimeError("No vision model configured")
        message = {"role": "user", "content": prompt, "images": [base64.b64encode(png).decode()]}
        return self.chat([message], model=self.vision_model)
