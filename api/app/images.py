"""Turning images into searchable text: OCR (Tesseract) plus an optional vision model."""
import io
import logging

from PIL import Image

log = logging.getLogger(__name__)

VISION_PROMPT = (
    "Describe this image from a company document for a search index. "
    "If it is a chart or table, name the title, axes and every value you can read, exactly. "
    "If it is a photo, describe what is shown. Answer in the language used in the image."
)


class ImageReader:
    def __init__(self, ocr_enabled: bool = True, ocr_languages: str = "deu+eng", vision=None):
        """vision: any object with describe_image(png_bytes, prompt) -> str, or None."""
        self.ocr_enabled = ocr_enabled
        self.ocr_languages = ocr_languages
        self.vision = vision

    def ocr(self, image: Image.Image) -> str:
        if not self.ocr_enabled:
            return ""
        try:
            import pytesseract

            # psm 6 = treat the page as one uniform block; reads table rows far more reliably
            return pytesseract.image_to_string(image, lang=self.ocr_languages, config="--psm 6").strip()
        except Exception as e:  # missing binary/language should not break ingestion
            log.warning("OCR failed: %s", e)
            return ""

    def describe(self, image: Image.Image) -> str:
        if self.vision is None:
            return ""
        try:
            return self.vision.describe_image(to_png(image), VISION_PROMPT).strip()
        except Exception as e:
            log.warning("Vision model failed: %s", e)
            return ""

    def read(self, image: Image.Image) -> tuple[str, str]:
        """Return (text, kind). kind is 'vision' if the vision model contributed, else 'ocr'."""
        description = self.describe(image)
        ocr_text = self.ocr(image)
        parts = []
        if description:
            parts.append(f"Image description: {description}")
        if ocr_text:
            parts.append(f"Text in image: {ocr_text}")
        return "\n".join(parts), ("vision" if description else "ocr")


def to_png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    return buffer.getvalue()
