"""Turns an uploaded file into text, page by page."""
from __future__ import annotations

import csv
import io
import tempfile
import threading
import warnings
import zipfile
from dataclasses import dataclass
from pathlib import Path

import docx
import openpyxl
import pypdfium2 as pdfium
from PIL import Image, ImageOps

from errors import ApiError
from rag.ocr import Ocr

KINDS = {
    ".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".csv": "csv", ".txt": "text", ".md": "text",
    ".png": "image", ".jpg": "image", ".jpeg": "image",
}
MAX_PAGES, MAX_OCR_PAGES, MAX_ROWS = 300, 40, 5000
MAX_UNZIPPED = 200 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 60_000_000
_pdf_lock = threading.Lock()  # PDFium is not thread-safe


@dataclass
class Page:
    number: int | None
    text: str


def kind_of(filename: str) -> str:
    kind = KINDS.get(Path(filename).suffix.lower())
    if not kind:
        raise ApiError(415, f"IRIS can read {', '.join(KINDS)} files.")
    return kind


def check_contents(kind: str, data: bytes) -> None:
    """Make sure the file is what its name says before any parser opens it."""
    if not data:
        raise ApiError(400, "The file is empty.")
    if kind == "pdf" and b"%PDF-" not in data[:1024]:
        raise ApiError(400, "This is not a real PDF file.")
    if kind in ("docx", "xlsx"):
        inside = "word/document.xml" if kind == "docx" else "xl/workbook.xml"
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if inside not in z.namelist():
                    raise zipfile.BadZipFile
                if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                    raise ApiError(400, "The file unpacks to something far too large.")
        except zipfile.BadZipFile:
            raise ApiError(400, f"This is not a real .{kind} file.") from None
    if kind == "image":
        open_image(data)
    if kind in ("text", "csv") and b"\x00" in data[:4096]:
        raise ApiError(400, "This is not a text file.")


def open_image(data: bytes) -> Image.Image:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data), formats=("PNG", "JPEG"))
            return ImageOps.exif_transpose(image).convert("RGB")
    except Exception:
        raise ApiError(400, "This image is damaged, too large, or not a PNG or JPEG.") from None


def ocr_image(image: Image.Image, ocr: Ocr) -> str:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "page.png"
        image.save(path)
        return ocr.read(path)


def decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def read_tables(path: Path, kind: str) -> dict[str, list[list]]:
    """Sheets of a spreadsheet as rows of values. Blank rows are dropped."""
    if kind == "csv":
        sheets = {"Sheet1": list(csv.reader(io.StringIO(decode(path.read_bytes()))))[:MAX_ROWS]}
    else:
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            sheets = {s.title: [list(r) for r in s.iter_rows(values_only=True, max_row=MAX_ROWS)] for s in book.worksheets}
        finally:
            book.close()
    return {name: [r for r in rows if any(c not in (None, "") for c in r)] for name, rows in sheets.items()}


def tables_in_text(text: str) -> dict[str, list[list]]:
    """Tables inside documents. Our own readers put " | " between the cells of a row."""
    tables, block = {}, []
    for line in [*text.splitlines(), ""]:
        cells = [c.strip() for c in line.split("|")]
        if len(cells) >= 3 and (not block or len(cells) == len(block[0])):
            block.append(cells)
            continue
        if len(block) >= 3:
            tables[f"Table {len(tables) + 1}"] = block
        block = [cells] if len(cells) >= 3 else []
    return tables


def row_text(row) -> str:
    return " | ".join("" if c is None else str(c) for c in row)


def extract(path: Path, kind: str, ocr: Ocr) -> tuple[list[Page], bool]:
    """Returns the pages, and whether text recognition was needed."""
    try:
        if kind == "pdf":
            return _pdf(path, ocr)
        if kind == "image":
            return [Page(None, ocr_image(open_image(path.read_bytes()), ocr))], True
        if kind == "docx":
            parts = []
            for item in docx.Document(str(path)).iter_inner_content():
                if hasattr(item, "rows"):
                    parts += [row_text(c.text.strip() for c in row.cells) for row in item.rows]
                elif item.text.strip():
                    parts.append(item.text.strip())
            return [Page(None, "\n".join(parts))], False
        if kind in ("xlsx", "csv"):
            sheets = read_tables(path, kind)
            return [Page(None, f"Sheet: {name}\n" + "\n".join(map(row_text, rows))) for name, rows in sheets.items()], False
        return [Page(None, decode(path.read_bytes()))], False
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(400, f"IRIS could not read this file ({type(exc).__name__}).") from exc


def _pdf(path: Path, ocr: Ocr) -> tuple[list[Page], bool]:
    pages, used = [], 0
    with _pdf_lock:
        pdf = pdfium.PdfDocument(str(path))
        try:
            if len(pdf) > MAX_PAGES:
                raise ApiError(400, f"The PDF has {len(pdf)} pages. The limit is {MAX_PAGES}.")
            for number, page in enumerate(pdf, 1):
                text = page.get_textpage().get_text_bounded().replace("\r\n", "\n").strip()
                if len(text) < 20 and ocr.engine and used < MAX_OCR_PAGES:  # a scan: no text layer
                    text = ocr_image(page.render(scale=2.5).to_pil().convert("RGB"), ocr) or text
                    used += 1
                pages.append(Page(number, text))
        finally:
            pdf.close()
    return pages, used > 0
