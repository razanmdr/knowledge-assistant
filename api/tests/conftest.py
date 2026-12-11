import dataclasses
import hashlib
import math
import re

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app, get_report_service, get_service, get_users
from app.rag import RagService
from app.reports import ReportService
from app.store import InMemoryStore
from app.users import User, create_token, hash_password

SECRET = "test-secret"
PASSWORD_HASH = hash_password("demo")  # one hash for all test users keeps the suite fast

USERS = {
    "anna": User("anna", "Anna Becker", "Personal", ("hr",), PASSWORD_HASH),
    "max": User("max", "Max Weber", "Qualität", ("qa",), PASSWORD_HASH),
    "lena": User("lena", "Lena Schmidt", "IT", ("admin",), PASSWORD_HASH),
    "gast": User("gast", "Gast", "", (), PASSWORD_HASH),
}

DIM = 128


def auth(user_id: str) -> dict:
    """Authorization header for a test user."""
    return {"Authorization": f"Bearer {create_token(USERS[user_id], SECRET, 1)}"}


class FakeClient:
    """Stands in for Ollama: hashed bag-of-words embeddings and an echoing 'LLM'."""

    def __init__(self, reply: str = "Fake answer [1]"):
        self.reply = reply
        self.last_messages = None
        self.chat_calls = 0

    def embed(self, texts):
        return [self._vector(t) for t in texts]

    def chat(self, messages, model=None):
        self.last_messages = messages
        self.chat_calls += 1
        return self.reply

    def chat_stream(self, messages):
        """Streams the reply in small pieces, like Ollama."""
        text = self.chat(messages)
        for i in range(0, len(text), 3):
            yield text[i : i + 3]

    def describe_image(self, png, prompt):
        return "Balkendiagramm Ausschussquote 2026: Januar 2,1 %, Februar 3,4 %"

    @staticmethod
    def _vector(text):
        vec = [0.0] * DIM
        for word in re.findall(r"\w+", text.lower()):
            vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


@pytest.fixture
def docs_dir(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "warranty.md").write_text("The NL-200 lens module comes with a warranty of 24 months from delivery.")
    (docs / "vpn.txt").write_text(
        "To request VPN access, open a ticket in the IT portal and ask your manager to approve it."
    )
    (docs / "ignored.csv").write_text("not,a,supported,file")
    return docs


@pytest.fixture
def service():
    return RagService(InMemoryStore(), FakeClient(), top_k=2)


@pytest.fixture
def report_service():
    return ReportService(FakeClient())


@pytest.fixture
def client(service, report_service, docs_dir, monkeypatch):
    test_settings = dataclasses.replace(settings, data_dir=str(docs_dir.parent), jwt_secret=SECRET)
    monkeypatch.setattr("app.main.settings", test_settings)
    app.dependency_overrides[get_service] = lambda: service
    app.dependency_overrides[get_report_service] = lambda: report_service
    app.dependency_overrides[get_users] = lambda: USERS
    # tests act as the admin unless they send other headers
    yield TestClient(app, headers=auth("lena"))
    app.dependency_overrides.clear()
