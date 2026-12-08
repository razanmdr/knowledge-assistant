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
    ],
)
def test_detect_language(question, expected):
    assert detect_language(question) == expected
