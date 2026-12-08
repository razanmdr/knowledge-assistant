import pytest

from app.documents import chunk_text, load_pages


def test_short_text_is_one_chunk():
    assert chunk_text("hello   world\n\nagain") == ["hello world again"]


def test_empty_text_gives_no_chunks():
    assert chunk_text("   \n ") == []


def test_long_text_is_split_with_overlap():
    text = " ".join(f"word{i}" for i in range(500))
    chunks = chunk_text(text, size=200, overlap=50)

    assert len(chunks) > 1
    assert all(len(c) <= 200 for c in chunks)
    # consecutive chunks share some text because of the overlap
    assert chunks[0][-20:].split()[-1] in chunks[1]
    # nothing is lost: the last word is in the last chunk
    assert chunks[-1].endswith("word499")


def test_overlap_must_be_smaller_than_size():
    with pytest.raises(ValueError):
        chunk_text("abc", size=10, overlap=10)


def test_load_pages_reads_only_supported_files(docs_dir):
    sources = {p.source for p in load_pages(docs_dir)}
    assert sources == {"warranty.md", "vpn.txt"}
