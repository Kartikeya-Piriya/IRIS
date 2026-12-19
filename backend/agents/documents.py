"""Builds the Word, PowerPoint and Excel files. The model only supplies words; layout and numbers are handled here."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import docx
import openpyxl
import pptx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from pptx.dml.color import RGBColor as PColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu, Inches
from pptx.util import Pt as PPt

INK, PALE = "12355B", "EAF0F6"
NOTICE = "Draft prepared by IRIS on this organisation's own computer. Check before approval."


def clean(text, limit: int = 4000) -> str:
    """Remove characters that Office files cannot hold, and Markdown marks that would show up as symbols."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", str(text if text is not None else ""))
    return re.sub(r"\*\*|__|^#+\s*|`", "", text, flags=re.M).strip()[:limit]


def show(value) -> str:
    if isinstance(value, bool) or value is None:
        return "" if value is None else str(value)
    if isinstance(value, (int, float)):
        return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"
    return clean(value, 300)


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# Word

def _shade(cell, colour: str) -> None:
    shade = OxmlElement("w:shd")
    for key, value in (("val", "clear"), ("color", "auto"), ("fill", colour)):
        shade.set(qn(f"w:{key}"), value)
    cell._tc.get_or_add_tcPr().append(shade)


def _cell(cell, text: str, bold=False, colour: str | None = None, right=False) -> None:
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT if right else WD_ALIGN_PARAGRAPH.LEFT
    run = paragraph.add_run(text)
    run.bold, run.font.size = bold, Pt(10)
    if colour:
        run.font.color.rgb = RGBColor.from_string(colour)


def word(path: Path, *, title, to, subject, sections, recommendation="", table: dict | None = None, reference="") -> None:
    document = docx.Document()
    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    for level, size in ((0, 22), (1, 13)):
        style = document.styles["Title" if level == 0 else f"Heading {level}"]
        style.font.name, style.font.size, style.font.color.rgb = "Calibri", Pt(size), RGBColor.from_string(INK)
        style.element.rPr.rFonts.set(qn("w:asciiTheme"), "minorHAnsi")
    document.add_heading(clean(title, 120), 0)

    details = document.add_table(rows=0, cols=2, style="Table Grid")
    for label, value in (("Reference", reference), ("Date", date.today().strftime("%d %B %Y")), ("To", to), ("Subject", subject)):
        if value:
            cells = details.add_row().cells
            _cell(cells[0], label, bold=True)
            _shade(cells[0], PALE)
            _cell(cells[1], clean(value, 300))
            cells[0].width, cells[1].width = Inches(1.3), Inches(4.9)

    for number, section in enumerate(sections, 1):
        document.add_heading(f"{number}. {re.sub(r'^[0-9.) ]+', '', clean(section['heading'], 120))}", 1)
        for line in clean(section["text"]).split("\n"):
            if line := line.strip():
                bullet = re.match(r"[-•*]\s+(.*)", line)
                document.add_paragraph(bullet[1] if bullet else line, style="List Bullet" if bullet else None)
    if table:
        document.add_heading(clean(table["title"], 120), 1)
        grid = document.add_table(rows=1, cols=len(table["columns"]), style="Table Grid")
        for cell, name in zip(grid.rows[0].cells, table["columns"]):
            _cell(cell, show(name), bold=True, colour="FFFFFF")
            _shade(cell, INK)
        repeat = OxmlElement("w:tblHeader")
        repeat.set(qn("w:val"), "true")
        grid.rows[0]._tr.get_or_add_trPr().append(repeat)
        for row in table["rows"][:60]:
            for cell, value in zip(grid.add_row().cells, row):
                _cell(cell, show(value), right=is_number(value))
    if recommendation:
        document.add_heading("Recommendation", 1)
        document.add_paragraph().add_run(clean(recommendation)).bold = True

    document.add_paragraph()
    sign = document.add_table(rows=2, cols=3, style="Table Grid")
    for cell, label in zip(sign.rows[0].cells, ("Prepared by", "Reviewed by", "Approved by")):
        _cell(cell, label, bold=True)
        _shade(cell, PALE)
    for cell in sign.rows[1].cells:
        _cell(cell, "\n\nName and signature")
    footer = document.sections[0].footer.paragraphs[0]
    footer.add_run(NOTICE).font.size = Pt(8)
    document.core_properties.author, document.core_properties.title = "IRIS", clean(title, 120)
    document.save(str(path))


# PowerPoint

def slides(path: Path, *, title, subtitle="", pages, table: dict | None = None) -> None:
    deck = pptx.Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    blank = deck.slide_layouts[6]
    ink = PColor.from_string(INK)

    def text(slide, words, left, top, width, height, size, bold=False, colour=ink):
        frame = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height)).text_frame
        frame.word_wrap = True
        for i, line in enumerate(words):
            paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            paragraph.space_after = PPt(10)
            run = paragraph.add_run()
            run.text, run.font.size, run.font.bold, run.font.name = line, PPt(size), bold, "Calibri"
            run.font.color.rgb = colour

    def new(heading):
        slide = deck.slides.add_slide(blank)
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.25), deck.slide_height)
        bar.fill.solid()
        bar.fill.fore_color.rgb = ink
        bar.line.fill.background()
        text(slide, [clean(heading, 90)], 0.8, 0.5, 11.8, 1, 32, bold=True)
        return slide

    cover = deck.slides.add_slide(blank)
    cover.background.fill.solid()
    cover.background.fill.fore_color.rgb = ink
    white = PColor(255, 255, 255)
    text(cover, [clean(title, 120)], 1, 2.4, 11.3, 1.8, 44, bold=True, colour=white)
    text(cover, [clean(subtitle, 160) or date.today().strftime("%d %B %Y")], 1, 4.5, 11.3, 1, 20, colour=white)
    for page in pages:
        points = [clean(b, 220) for b in page["bullets"] if clean(b)][:6]
        text(new(page["title"]), [f"•  {p}" for p in points], 0.8, 1.8, 11.6, 5, 20 if sum(map(len, points)) < 600 else 16, colour=PColor(40, 40, 40))
    if table:
        rows = table["rows"][:10]
        grid = new(table["title"]).shapes.add_table(
            len(rows) + 1, len(table["columns"]), Inches(0.8), Inches(1.8), Inches(11.7), Emu(int(Inches(0.42)) * (len(rows) + 1))
        ).table
        for r, row in enumerate([table["columns"], *rows]):
            for c, value in enumerate(row):
                cell = grid.cell(r, c)
                cell.text = show(value)
                cell.fill.solid()
                cell.fill.fore_color.rgb = ink if r == 0 else PColor.from_string(PALE if r % 2 else "FFFFFF")
                font = cell.text_frame.paragraphs[0].runs[0].font if cell.text else cell.text_frame.paragraphs[0].font
                font.size, font.bold = PPt(14), r == 0
                font.color.rgb = white if r == 0 else PColor(40, 40, 40)
    deck.core_properties.author, deck.core_properties.title = "IRIS", clean(title, 120)
    deck.save(str(path))


# Excel

def excel(path: Path, *, title, tables: list[dict]) -> None:
    book = openpyxl.Workbook()
    book.remove(book.active)
    line = Border(bottom=Side(style="thin", color="D0D7DE"))
    for table in tables:
        sheet = book.create_sheet(re.sub(r"[\[\]:*?/\\']", " ", clean(table["title"], 31)).strip() or "Sheet")
        sheet.append([])
        sheet["A1"] = clean(title, 120)
        sheet["A1"].font = Font(bold=True, size=14, color=INK)
        for r, row in enumerate([table["columns"], *table["rows"]], 3):
            for c, value in enumerate(row, 1):
                cell = sheet.cell(r, c)
                cell.value = value if is_number(value) else clean(value, 2000)
                if isinstance(cell.value, str):
                    cell.data_type = "s"  # text that starts with "=" stays text, never a formula
                cell.border, cell.alignment = line, Alignment(vertical="top", wrap_text=not is_number(value))
                if r == 3:
                    cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=INK)
                elif is_number(value):
                    cell.number_format = "#,##0" if float(value).is_integer() else "#,##0.00"
        for c in range(1, len(table["columns"]) + 1):
            longest = max(len(show(row[c - 1])) for row in [table["columns"], *table["rows"]])
            sheet.column_dimensions[get_column_letter(c)].width = min(max(longest + 3, 10), 48)
        sheet.freeze_panes = "A4"
        sheet.auto_filter.ref = f"A3:{get_column_letter(len(table['columns']))}{len(table['rows']) + 3}"
    book.properties.creator, book.properties.title = "IRIS", clean(title, 120)
    book.save(path)


def verify(path: Path, kind: str) -> bool:
    """Open the finished file again and make sure there is something in it."""
    try:
        if kind == "docx":
            return len([p for p in docx.Document(str(path)).paragraphs if p.text.strip()]) >= 3
        if kind == "pptx":
            return all(any(s.has_text_frame and s.text_frame.text.strip() for s in slide.shapes) for slide in pptx.Presentation(str(path)).slides)
        if kind == "xlsx":
            book = openpyxl.load_workbook(path)
            return bool(book.worksheets) and all(s.max_row > 3 for s in book.worksheets)
        return False
    except Exception:
        return False
