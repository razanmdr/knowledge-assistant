"""Loading documents from disk and splitting them into chunks."""
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

SUPPORTED_SUFFIXES = {".pdf", ".md", ".txt"}


@dataclass
class Page:
    source: str
    page: int | None  # 1-based page number for PDFs, None for text files
    text: str


def load_pages(docs_dir: str | Path) -> list[Page]:
    """Read every supported file in docs_dir. PDFs are split per page so answers can cite page numbers."""
    pages: list[Page] = []
    for path in sorted(Path(docs_dir).rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        if path.suffix.lower() == ".pdf":
            for number, pdf_page in enumerate(PdfReader(path).pages, start=1):
                pages.append(Page(path.name, number, pdf_page.extract_text() or ""))
        else:
            pages.append(Page(path.name, None, path.read_text(encoding="utf-8", errors="ignore")))
    return pages


def chunk_text(text: str, size: int = 800, overlap: int = 150) -> list[str]:
    """Split text into overlapping chunks of about `size` characters, preferring to cut at spaces."""
    if overlap >= size:
        raise ValueError("overlap must be smaller than size")
    text = " ".join(text.split())
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            space = text.rfind(" ", start, end)
            if space > start + size // 2:
                end = space
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [c for c in chunks if c]
