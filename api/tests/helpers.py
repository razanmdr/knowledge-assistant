"""Builds small test files (PDFs, images, Excel) in memory."""
import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

plt.rcParams["pdf.fonttype"] = 42  # real fonts, so pypdf can extract the text


def text_pdf(*pages: str, with_image: bool = False) -> bytes:
    buffer = io.BytesIO()
    from matplotlib.backends.backend_pdf import PdfPages

    with PdfPages(buffer) as pdf:
        for text in pages:
            fig = plt.figure(figsize=(8.27, 11.69))
            fig.text(0.1, 0.9, text, fontsize=12, va="top", wrap=True)
            if with_image:
                ax = fig.add_axes([0.1, 0.2, 0.8, 0.4])
                ax.imshow(np.random.default_rng(0).random((200, 300)), aspect="auto")
                ax.axis("off")
            pdf.savefig(fig)
            plt.close(fig)
    return buffer.getvalue()


def text_image(text: str, size=(1400, 300)) -> Image.Image:
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    draw.text((40, 100), text, fill="black", font=ImageFont.load_default(size=56))
    return image


def scanned_pdf(text: str) -> bytes:
    buffer = io.BytesIO()
    text_image(text, size=(1654, 2339)).save(buffer, format="PDF", resolution=200)
    return buffer.getvalue()


def excel(frames: dict[str, pd.DataFrame]) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for sheet, df in frames.items():
            df.to_excel(writer, sheet_name=sheet, index=False)
    return buffer.getvalue()
