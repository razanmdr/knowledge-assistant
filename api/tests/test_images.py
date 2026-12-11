"""OCR for scanned pages and image files, vision descriptions for embedded charts."""
import shutil

import pytest

from app.documents import load_pages, pdf_pages
from app.images import ImageReader
from tests.conftest import FakeClient
from tests.helpers import scanned_pdf, text_image, text_pdf

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")


class FakeOcrReader(ImageReader):
    """OCR without Tesseract, so the routing logic can be tested anywhere."""

    def ocr(self, image):
        return "Lieferantenbewertung Optikwerk Note 2"


def test_text_pages_are_read_directly_without_ocr():
    pages = pdf_pages(text_pdf("Garantie 24 Monate ab Lieferung."), "a.pdf", FakeOcrReader())

    assert len(pages) == 1
    assert pages[0].kind == "text"
    assert "24 Monate" in pages[0].text


def test_scanned_page_goes_through_ocr():
    pages = pdf_pages(scanned_pdf("ignored by fake"), "scan.pdf", FakeOcrReader())

    assert [(p.page, p.kind) for p in pages] == [(1, "ocr")]
    assert "Optikwerk" in pages[0].text


def test_scanned_page_with_vision_model_gets_a_description():
    reader = FakeOcrReader(vision=FakeClient())

    [page] = pdf_pages(scanned_pdf("x"), "scan.pdf", reader)

    assert page.kind == "vision"
    assert "Bildbeschreibung: Balkendiagramm" in page.text
    assert "Text im Bild: Lieferantenbewertung" in page.text


def test_embedded_charts_are_described_when_a_vision_model_is_set():
    data = text_pdf("Qualitätsbericht Q2 mit Diagramm der Ausschussquote.", with_image=True)

    pages = pdf_pages(data, "q2.pdf", ImageReader(ocr_enabled=False, vision=FakeClient()))

    kinds = [p.kind for p in pages]
    assert kinds == ["text", "vision"]
    assert pages[1].text.startswith("Abbildung auf Seite 1: Balkendiagramm")


def test_embedded_charts_are_skipped_without_vision_model():
    data = text_pdf("Qualitätsbericht Q2 mit Diagramm.", with_image=True)
    assert [p.kind for p in pdf_pages(data, "q2.pdf", ImageReader(ocr_enabled=False))] == ["text"]


def test_image_files_are_indexed(tmp_path):
    text_image("x").save(tmp_path / "chart.png")

    [page] = load_pages(tmp_path, FakeOcrReader())

    assert (page.source, page.page, page.kind) == ("chart.png", None, "ocr")


def test_vision_errors_do_not_break_ingestion():
    class BrokenVision:
        def describe_image(self, png, prompt):
            raise RuntimeError("model not pulled")

    reader = FakeOcrReader(vision=BrokenVision())
    [page] = pdf_pages(scanned_pdf("x"), "scan.pdf", reader)
    assert page.kind == "ocr"


def test_ingest_stores_kind_and_shows_image_documents(client, docs_dir, service):
    (docs_dir / "scan.pdf").write_bytes(scanned_pdf("x"))
    service.image_reader = FakeOcrReader()

    client.post("/ingest")

    docs = {d["source"]: d["has_images"] for d in client.get("/documents").json()}
    assert docs["scan.pdf"] is True
    assert docs["warranty.md"] is False
    response = client.post("/ask", json={"question": "Lieferantenbewertung Optikwerk Note"})
    assert response.json()["sources"][0]["kind"] == "ocr"


@needs_tesseract
def test_real_ocr_reads_a_scanned_pdf():
    [page] = pdf_pages(scanned_pdf("Reklamationen Mai: 7"), "scan.pdf", ImageReader(ocr_languages="deu+eng"))

    assert page.kind == "ocr"
    assert "Reklamationen" in page.text
