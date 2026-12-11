import pytest

from app.rag import detect_language


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Wie läuft die Wareneingangsprüfung ab?", "de"),
        ("Wer ist der Geschäftsführer?", "de"),
        ("Was ist die Garantie?", "de"),
        ("What is the warranty period of the NL-200?", "en"),
        ("How do I request VPN access?", "en"),
        ("Berapa harga DOD itik hibrida?", "id"),
        ("Bagaimana cara mengirim lovebird ke luar kota?", "id"),
        ("Kapan peneropongan telur dilakukan?", "id"),
        ("Harga lovebird olive?", "id"),
        ("What is the price of a lovebird?", "en"),
        ("NL-200", "en"),
    ],
)
def test_detect_language(question, expected):
    assert detect_language(question) == expected


def test_embedding_prefixes_only_for_nomic():
    from app.rag import embedding_prefixes

    assert embedding_prefixes("nomic-embed-text") == ("search_document: ", "search_query: ")
    assert embedding_prefixes("bge-m3") == ("", "")
