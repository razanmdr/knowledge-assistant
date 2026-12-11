"""Loading documents from disk and splitting them into chunks."""
import io
import logging
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from pypdf import PdfReader

from .images import ImageReader
from .users import PUBLIC

log = logging.getLogger(__name__)

TEXT_SUFFIXES = {".md", ".txt"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}
SUPPORTED_SUFFIXES = {".pdf"} | TEXT_SUFFIXES | IMAGE_SUFFIXES

MIN_PAGE_TEXT = 25  # fewer characters than this = probably a scanned page
MIN_IMAGE_SIDE = 150  # skip logos and icons embedded in PDFs
MAX_IMAGES_PER_PDF = 10  # vision models are slow; keep ingestion time predictable


@dataclass
class Page:
    source: str
    page: int | None  # 1-based page number for PDFs, None otherwise
    text: str
    kind: str = "text"  # text | ocr | vision
    access: str = PUBLIC  # document group, see users.py


def load_pages(docs_dir: str | Path, reader: ImageReader | None = None) -> list[Page]:
    """Read every supported file in docs_dir. The first sub-folder decides who may read it."""
    root = Path(docs_dir)
    reader = reader or ImageReader(ocr_enabled=False)
    pages: list[Page] = []
    for path in sorted(root.rglob("*")):
        suffix = path.suffix.lower()
        if not path.is_file() or suffix not in SUPPORTED_SUFFIXES:
            continue
        relative = path.relative_to(root)
        access = relative.parts[0].lower() if len(relative.parts) > 1 else PUBLIC
        if suffix == ".pdf":
            found = pdf_pages(path.read_bytes(), path.name, reader)
        elif suffix in IMAGE_SUFFIXES:
            text, kind = reader.read(Image.open(path))
            found = [Page(path.name, None, text, kind)] if text else []
        else:
            found = [Page(path.name, None, path.read_text(encoding="utf-8", errors="ignore"))]
        for page in found:
            page.access = access
        pages += found
    return pages


def pdf_pages(data: bytes, source: str, reader: ImageReader) -> list[Page]:
    """Text per page. Scanned pages go through OCR; embedded charts/photos through the vision model."""
    pdf = PdfReader(io.BytesIO(data))
    pages: list[Page] = []
    described = 0
    for number, pdf_page in enumerate(pdf.pages, start=1):
        text = (pdf_page.extract_text() or "").strip()
        if len(text) >= MIN_PAGE_TEXT:
            pages.append(Page(source, number, text))
        else:
            image = render_page(data, number - 1)
            ocr_text, kind = reader.read(image) if image is not None else ("", "ocr")
            if ocr_text:
                pages.append(Page(source, number, ocr_text, kind))
            continue  # a scanned page *is* the image; no need to look for embedded ones

        if reader.vision is None:
            continue
        for embedded in _embedded_images(pdf_page):
            if described >= MAX_IMAGES_PER_PDF:
                break
            description = reader.describe(embedded)
            if description:
                pages.append(Page(source, number, f"Abbildung auf Seite {number}: {description}", "vision"))
                described += 1
    return pages


def render_page(data: bytes, index: int, scale: float = 2.5) -> Image.Image | None:
    try:
        import pypdfium2 as pdfium

        return pdfium.PdfDocument(data)[index].render(scale=scale).to_pil()
    except Exception as e:
        log.warning("Could not render PDF page %s: %s", index + 1, e)
        return None


def _embedded_images(pdf_page) -> list[Image.Image]:
    images = []
    try:
        for item in pdf_page.images:
            image = item.image
            if image is not None and min(image.size) >= MIN_IMAGE_SIDE:
                images.append(image)
    except Exception as e:
        log.warning("Could not read embedded images: %s", e)
    return images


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
