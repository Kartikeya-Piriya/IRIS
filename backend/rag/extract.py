"""Turns an uploaded file into text, page by page."""
from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
import tempfile
import threading
import warnings
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

import docx
import openpyxl
import pptx
import pypdfium2 as pdfium
from PIL import Image, ImageOps

from errors import ApiError
from rag.ocr import Ocr

KINDS = {
    ".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".pptx": "pptx", ".csv": "csv", ".html": "html", ".htm": "html",
    **dict.fromkeys((".doc", ".rtf", ".odt"), "oldword"),  # read with a tool that comes with macOS
    **dict.fromkeys((".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif"), "image"),
}
IMAGE_FORMATS = ("PNG", "JPEG", "WEBP", "GIF", "BMP", "TIFF")
# Programs, archives, sound and video. Any other file is accepted if it turns out to be plain text.
REFUSED = set(".exe .dll .msi .app .dmg .pkg .apk .iso .bin .so .dylib .jar .zip .rar .7z .gz .tar .mp3 .wav .m4a .mp4 .mov .avi .mkv".split())
OFFLINE = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]
MAX_PAGES, MAX_OCR_PAGES, MAX_ROWS = 300, 40, 5000
MAX_UNZIPPED = 200 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 60_000_000
_pdf_lock = threading.Lock()  # PDFium is not thread-safe


@dataclass
class Page:
    number: int | None
    text: str


def cannot_read(filename: str) -> ApiError:
    name = Path(filename).suffix.lower() or "this kind of"
    return ApiError(415, f"IRIS cannot read {name} files. If it is a document, export it as a PDF and upload that.")


def kind_of(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in REFUSED:
        raise cannot_read(filename)
    return KINDS.get(suffix, "text")


def check_contents(kind: str, data: bytes, filename: str = "") -> None:
    """Make sure the file is what its name says before any parser opens it."""
    if not data:
        raise ApiError(400, "The file is empty.")
    if kind == "pdf" and b"%PDF-" not in data[:1024]:
        raise ApiError(400, "This is not a real PDF file.")
    if kind in ("docx", "xlsx", "pptx"):
        inside = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml", "pptx": "ppt/presentation.xml"}[kind]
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
    if kind in ("text", "csv", "html"):
        start = data[:65536]
        odd = sum(b < 9 or 13 < b < 32 for b in start)
        if b"\x00" in start or odd > len(start) / 100:  # not text, whatever its name says
            raise cannot_read(filename)
    if kind == "oldword" and not shutil.which("textutil"):
        raise ApiError(415, "IRIS can only read this kind of file on a Mac. Save it as .docx or PDF and upload that.")


def from_heic(data: bytes) -> bytes:
    """iPhone photos. macOS converts them."""
    with tempfile.TemporaryDirectory() as folder:
        photo, out = Path(folder) / "photo.heic", Path(folder) / "photo.png"
        photo.write_bytes(data)
        subprocess.run([*OFFLINE, "sips", "-s", "format", "png", str(photo), "--out", str(out)], check=True, capture_output=True, timeout=60)
        return out.read_bytes()


def open_image(data: bytes) -> Image.Image:
    try:
        if data[4:8] == b"ftyp" and shutil.which("sips"):
            data = from_heic(data)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data), formats=IMAGE_FORMATS)
            return ImageOps.exif_transpose(image).convert("RGB")
    except Exception:
        raise ApiError(400, "IRIS could not open this image. It may be damaged or too large. PNG and JPG work best.") from None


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


class _PageText(HTMLParser):
    """The words of a web page, without its scripts and styles."""

    def __init__(self):
        super().__init__()
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        self._skip += tag in ("script", "style")
        self.parts.append(" | " if tag in ("td", "th") else "\n" if tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4") else "")

    def handle_endtag(self, tag):
        self._skip -= tag in ("script", "style") and self._skip > 0

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(re.sub(r"\s+", " ", data))


def html_text(source: str) -> str:
    page = _PageText()
    page.feed(source)
    lines = (line.strip().removeprefix("|").strip() for line in "".join(page.parts).splitlines())
    return "\n".join(line for line in lines if line)


def slide_lines(shapes) -> list[str]:
    lines = []
    for shape in shapes:
        if shape.has_text_frame:
            lines += [p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip()]
        elif getattr(shape, "has_table", False) and shape.has_table:
            lines += [row_text(c.text.strip() for c in row.cells) for row in shape.table.rows]
        elif hasattr(shape, "shapes"):  # a group
            lines += slide_lines(shape.shapes)
    return lines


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
        if kind == "pptx":
            return [Page(i, "\n".join(slide_lines(s.shapes))) for i, s in enumerate(pptx.Presentation(str(path)).slides, 1)], False
        if kind == "html":
            return [Page(None, html_text(decode(path.read_bytes())))], False
        if kind == "oldword":
            done = subprocess.run([*OFFLINE, "textutil", "-convert", "txt", "-stdout", str(path)], check=True, capture_output=True, timeout=60)
            return [Page(None, done.stdout.decode("utf-8", "replace"))], False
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
