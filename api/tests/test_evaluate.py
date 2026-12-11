"""The evaluation harness, run with the fake model."""
from pathlib import Path

import pytest

from app.evaluate import Case, answer_matches, evaluate, load_cases, markdown, summary
from app.rag import RagService
from app.store import InMemoryStore
from app.users import load_users
from tests.conftest import USERS, FakeClient

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def docs(tmp_path):
    (tmp_path / "harga.md").write_text("Harga DOD itik hibrida untuk pembelian 100 ekor adalah Rp 7.000 per ekor.")
    (tmp_path / "hr").mkdir()
    (tmp_path / "hr" / "gaji.md").write_text("Gaji staf kandang adalah Rp 2.500.000 per bulan.")
    return tmp_path


def test_answer_matching():
    assert answer_matches(Case("q", expect=["7.000"]), "Harganya Rp 7.000 per ekor [1].")
    assert not answer_matches(Case("q", expect=["7.000"]), "Harganya Rp 8.000.")
    assert answer_matches(Case("q", no_answer=True), "Saya tidak menemukan informasi tentang itu di dokumen.")
    assert not answer_matches(Case("q", no_answer=True), "Rp 7.000")
    assert not answer_matches(Case("q", expect=["7.000"]), "I couldn't find any information about that in the documents.")


def test_evaluate_scores_retrieval_answers_and_access(docs):
    service = RagService(InMemoryStore(), FakeClient("Harganya Rp 7.000 [1]."), top_k=2)
    service.ingest(str(docs))
    cases = [
        Case("Berapa harga DOD itik hibrida 100 ekor?", user="gast", sources=["harga.md"], expect=["7.000"]),
        Case("Berapa gaji staf kandang?", user="gast", no_answer=True),
    ]

    results = evaluate(service, cases, USERS, log=lambda _: None)
    stats = summary(results)

    assert results[0].rank == 1
    assert results[0].answer_ok is True
    assert all(r.leak is False for r in results)  # gast never sees hr/gaji.md
    assert "gaji.md" not in results[1].retrieved
    assert stats["hit_rate"] == 1.0
    assert stats["mrr"] == 1.0
    assert stats["leaks"] == 0
    assert "| Retrieval hit rate | 100 % |" in markdown(results, stats, "test")


def test_retrieval_only_skips_the_model(docs):
    client = FakeClient()
    service = RagService(InMemoryStore(), client, top_k=2)
    service.ingest(str(docs))

    results = evaluate(service, [Case("harga DOD", user="gast", sources=["harga.md"])], USERS, retrieval_only=True, log=lambda _: None)

    assert client.chat_calls == 0
    assert results[0].answer is None
    assert summary(results)["answer_accuracy"] is None


def test_unknown_user_in_question_set_is_an_error(docs):
    service = RagService(InMemoryStore(), FakeClient(), top_k=2)
    service.ingest(str(docs))
    with pytest.raises(ValueError, match="Unknown user 'nobody'"):
        evaluate(service, [Case("x", user="nobody")], USERS, log=lambda _: None)


@pytest.mark.parametrize("dataset", ["nordlicht", "peternakan"])
def test_shipped_question_sets_are_valid(dataset):
    """Every question names a real user and real files of its dataset."""
    data = ROOT / "datasets" / dataset
    cases = load_cases(data / "eval.yaml")
    users = load_users(data / "users.json")
    files = {p.name for p in (data / "docs").rglob("*") if p.is_file()}

    assert len(cases) >= 10
    for case in cases:
        assert case.user in users, case.question
        assert set(case.sources) <= files, case.question
        assert case.no_answer or case.sources, case.question
