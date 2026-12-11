"""Streaming answers (server-sent events) and report progress."""
import json

from app.rag import RagService
from app.store import InMemoryStore
from tests.conftest import FakeClient
from tests.helpers import excel
from tests.test_reports import SALES


def events(response) -> list[dict]:
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def stream_service(reply: str, docs_dir) -> RagService:
    service = RagService(InMemoryStore(), FakeClient(reply), top_k=2)
    service.ingest(str(docs_dir))
    return service


def test_service_streams_tokens_then_sources(docs_dir):
    service = stream_service("The warranty is 24 months [1].", docs_dir)

    out = list(service.ask_stream("How long is the NL-200 warranty?"))

    assert "".join(e["text"] for e in out if e["type"] == "token") == "The warranty is 24 months [1]."
    done = out[-1]
    assert done["type"] == "done"
    assert done["answer"] == "The warranty is 24 months [1]."
    assert done["hits"][0].source == "warranty.md"


def test_no_answer_marker_is_never_streamed(docs_dir):
    service = stream_service("NO_ANSWER", docs_dir)

    out = list(service.ask_stream("Who is the CEO?"))

    assert [e["type"] for e in out] == ["done"]
    assert out[0]["answer"] == "I couldn't find any information about that in the documents."
    assert out[0]["hits"] == []


def test_answers_starting_like_the_marker_are_released(docs_dir):
    service = stream_service("NOTE: the warranty is 24 months.", docs_dir)

    out = list(service.ask_stream("warranty?"))

    assert "".join(e["text"] for e in out if e["type"] == "token") == "NOTE: the warranty is 24 months."


def test_stream_before_indexing_says_so(docs_dir):
    service = RagService(InMemoryStore(), FakeClient(), top_k=2)
    [done] = list(service.ask_stream("Berapa harga DOD?"))
    assert done["answer"] == "Belum ada dokumen yang diindeks. Klik 'Indeks ulang' dulu."


def test_stream_endpoint(client, service):
    client.post("/ingest")

    response = client.post("/ask/stream", json={"question": "How long is the NL-200 warranty?"})

    assert response.headers["content-type"].startswith("text/event-stream")
    out = events(response)
    assert "".join(e["text"] for e in out if e["type"] == "token") == "Fake answer [1]"
    assert out[-1]["type"] == "done"
    assert out[-1]["sources"][0]["source"] == "warranty.md"


def test_stream_endpoint_reports_model_errors(client, service):
    import httpx

    client.post("/ingest")

    def broken(_messages):
        raise httpx.ConnectError("down")
        yield  # pragma: no cover

    service.client.chat_stream = broken
    out = events(client.post("/ask/stream", json={"question": "warranty?"}))

    assert out == [{"type": "error", "detail": "Language model is not reachable. Is Ollama running?"}]


def test_report_stream_sends_progress_then_report(client, report_service):
    report_service.client = FakeClient("## Management Summary\n- ok")

    response = client.post(
        "/reports/stream",
        files=[("files", ("vertrieb.xlsx", excel({"S": SALES}), "application/octet-stream"))],
        data={"title": "Test", "language": "de"},
    )

    out = events(response)
    progress = [e for e in out if e["type"] == "progress"]
    assert [p["message"] for p in progress] == ["Lese vertrieb.xlsx", "Schreibe den Bericht", "Prüfe die Zahlen"]
    assert [p["step"] for p in progress] == [1, 2, 3]
    assert all(p["total"] == 3 for p in progress)
    assert out[-1]["type"] == "done"
    assert out[-1]["report"]["title"] == "Test"


def test_report_stream_sends_errors(client):
    out = events(client.post("/reports/stream", files=[("files", ("a.docx", b"x", "application/octet-stream"))]))
    assert out[-1]["type"] == "error"
    assert "Unsupported file type" in out[-1]["detail"]
