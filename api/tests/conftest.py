import hashlib
import math
import re

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_service
from app.rag import RagService
from app.store import InMemoryStore

DIM = 128


class FakeClient:
    """Stands in for Ollama: hashed bag-of-words embeddings and an echoing 'LLM'."""

    def __init__(self):
        self.last_messages = None

    def embed(self, texts):
        return [self._vector(t) for t in texts]

    def chat(self, messages):
        self.last_messages = messages
        return "Fake answer [1]"

    @staticmethod
    def _vector(text):
        vec = [0.0] * DIM
        for word in re.findall(r"\w+", text.lower()):
            vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


@pytest.fixture
def docs_dir(tmp_path):
    (tmp_path / "warranty.md").write_text(
        "The NL-200 lens module comes with a warranty of 24 months from delivery."
    )
    (tmp_path / "vpn.txt").write_text(
        "To request VPN access, open a ticket in the IT portal and ask your manager to approve it."
    )
    (tmp_path / "ignored.csv").write_text("not,a,supported,file")
    return tmp_path


@pytest.fixture
def service():
    return RagService(InMemoryStore(), FakeClient(), top_k=2)


@pytest.fixture
def client(service, docs_dir, monkeypatch):
    monkeypatch.setattr("app.main.settings", type("S", (), {"docs_dir": str(docs_dir)})())
    app.dependency_overrides[get_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()
