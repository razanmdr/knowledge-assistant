def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_stats_empty_before_ingest(client):
    assert client.get("/stats").json() == {"documents": 0, "chunks": 0}


def test_ingest_indexes_supported_documents(client):
    response = client.post("/ingest")

    assert response.status_code == 200
    assert response.json() == {"documents": 2, "chunks": 2}


def test_documents_lists_indexed_files(client):
    assert client.get("/documents").json() == []

    client.post("/ingest")

    assert client.get("/documents").json() == [
        {"source": "vpn.txt", "access": "public", "chunks": 1, "has_images": False},
        {"source": "warranty.md", "access": "public", "chunks": 1, "has_images": False},
    ]


def test_ingest_empty_folder_returns_400(client, docs_dir):
    for f in docs_dir.iterdir():
        f.unlink()

    response = client.post("/ingest")

    assert response.status_code == 400
    assert "No .pdf, .md, .txt or image documents" in response.json()["detail"]


def test_ask_before_ingest_explains_what_to_do(client):
    response = client.post("/ask", json={"question": "What is the warranty?"})

    assert response.status_code == 200
    assert "Re-index" in response.json()["answer"]
    assert response.json()["sources"] == []


def test_ask_returns_answer_with_most_relevant_source_first(client, service):
    client.post("/ingest")

    response = client.post("/ask", json={"question": "How long is the warranty of the NL-200 lens module?"})

    body = response.json()
    assert response.status_code == 200
    assert body["answer"] == "Fake answer [1]"
    assert body["sources"][0]["source"] == "warranty.md"
    assert body["sources"][0]["score"] > body["sources"][1]["score"]


def test_ask_sends_retrieved_context_to_llm(client, service):
    client.post("/ingest")

    client.post("/ask", json={"question": "How do I get VPN access?"})

    system, user = service.client.last_messages
    assert system["role"] == "system"
    assert "open a ticket in the IT portal" in user["content"]
    assert "Question: How do I get VPN access?" in user["content"]
    assert user["content"].endswith("Answer in English.")


def test_ask_rejects_blank_question(client):
    assert client.post("/ask", json={"question": ""}).status_code == 422
    assert client.post("/ask", json={"question": "   "}).status_code == 422


def test_ask_returns_502_when_llm_is_down(client, service):
    import httpx

    client.post("/ingest")

    def broken_chat(_messages):
        raise httpx.ConnectError("connection refused")

    service.client.chat = broken_chat
    response = client.post("/ask", json={"question": "warranty?"})

    assert response.status_code == 502
    assert "Ollama" in response.json()["detail"]


def test_german_question_gets_german_instruction(client, service):
    client.post("/ingest")

    client.post("/ask", json={"question": "Wie lange gilt die Garantie für das Objektiv?"})

    assert service.client.last_messages[1]["content"].endswith("Antworte auf Deutsch.")


def test_no_answer_from_model_hides_sources(client, service):
    client.post("/ingest")
    service.client.chat = lambda _messages: "NO_ANSWER"

    response = client.post("/ask", json={"question": "Wer ist der Geschäftsführer?"})

    assert response.json() == {
        "answer": "Dazu habe ich in den Dokumenten keine Informationen gefunden.",
        "sources": [],
    }


def test_passages_below_min_score_are_dropped(client, service):
    client.post("/ingest")
    service.min_score = 0.99

    response = client.post("/ask", json={"question": "Who is the CEO?"})

    assert response.json()["sources"] == []
    assert "couldn't find" in response.json()["answer"]
    assert service.client.last_messages is None  # model not called at all
