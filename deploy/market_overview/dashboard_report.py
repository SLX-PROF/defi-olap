"""Печатный отчёт по данным, отрисованным в открытом дашборде."""

import base64
import binascii
from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from PIL import Image as PillowImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONT_DIR = "/usr/share/fonts/truetype/dejavu"
pdfmetrics.registerFont(TTFont("DeFi", f"{FONT_DIR}/DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DeFi Bold", f"{FONT_DIR}/DejaVuSans-Bold.ttf"))
INK = colors.HexColor("#172c2c")
MUTED = colors.HexColor("#4a625e")
ACCENT = colors.HexColor("#08786c")
RULE = colors.HexColor("#d3e2e0")
PALE = colors.HexColor("#f1f8f6")

BODY = ParagraphStyle("Body", fontName="DeFi", fontSize=9, leading=13, textColor=INK)
NOTE = ParagraphStyle("Note", parent=BODY, fontSize=8, leading=12, textColor=MUTED)
TITLE = ParagraphStyle("Title", parent=BODY, fontName="DeFi Bold", fontSize=25, leading=31)
HEADING = ParagraphStyle("Heading", parent=BODY, fontName="DeFi Bold", fontSize=12, leading=17,
                         spaceBefore=11, spaceAfter=6, keepWithNext=True)
VALUE = ParagraphStyle("Value", parent=BODY, fontName="DeFi Bold", fontSize=17, leading=23)
CELL = ParagraphStyle("Cell", parent=BODY, fontSize=8, leading=11)
NUMBER = ParagraphStyle("Number", parent=CELL, alignment=TA_RIGHT)
TH = ParagraphStyle("Column", parent=NOTE, fontName="DeFi Bold")


def cleaned(value, length=256):
    if not isinstance(value, str) or len(value) > length:
        raise ValueError("Недопустимый текст в выгрузке")
    return " ".join(value.split())


def paragraph(value, style=BODY):
    return Paragraph(escape(cleaned(value)), style)


def page_chrome(canvas, document):
    canvas.setStrokeColor(ACCENT)
    canvas.setLineWidth(1)
    canvas.line(document.leftMargin, A4[1] - 14 * mm, A4[0] - document.rightMargin, A4[1] - 14 * mm)
    canvas.setFont("DeFi Bold", 9)
    canvas.setFillColor(ACCENT)
    canvas.drawString(document.leftMargin, A4[1] - 11 * mm, "DeFi OLAP")
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(.5)
    canvas.line(document.leftMargin, 14 * mm, A4[0] - document.rightMargin, 14 * mm)
    canvas.setFillColor(MUTED)
    canvas.setFont("DeFi", 8)
    canvas.drawString(document.leftMargin, 9.5 * mm, "Обзор рынка")
    canvas.drawRightString(A4[0] - document.rightMargin, 9.5 * mm, str(document.page))


def figure(value, width):
    if not isinstance(value, str) or not value.startswith("data:image/png;base64,"):
        raise ValueError("Выгрузка содержит неподдерживаемое изображение")
    try:
        png = base64.b64decode(value.partition(",")[2], validate=True)
        with PillowImage.open(BytesIO(png), formats=["PNG"]) as source:
            w, h = source.size
            if w * h > 4_500_000:
                raise ValueError("Диаграмма слишком большая")
            source.verify()
    except (binascii.Error, OSError, PillowImage.DecompressionBombError) as error:
        raise ValueError("Не удалось прочитать изображение диаграммы") from error
    scale = min(width / w, 185 * mm / h)
    chart = Image(BytesIO(png), width=w * scale, height=h * scale)
    chart.hAlign = "LEFT"
    return chart


def report_table(block, width):
    cols, rows = block.get("columns"), block.get("rows")
    if not isinstance(cols, list) or not 1 <= len(cols) <= 16 or not isinstance(rows, list) or len(rows) > 1000:
        raise ValueError("Недопустимая таблица в выгрузке")
    column_count = len(cols)
    rendered = [[paragraph(col, TH) for col in cols]]
    for row in rows:
        if not isinstance(row, list) or len(row) != column_count:
            raise ValueError("Неполная строка таблицы в выгрузке")
        rendered.append([paragraph(value, NUMBER if index else CELL) for index, value in enumerate(row)])
    first = width * .32 if column_count > 1 else width
    widths = [first] + [(width - first) / (column_count - 1)] * (column_count - 1) if column_count > 1 else [width]
    return Table(rendered, colWidths=widths, repeatRows=1, splitInRow=1, style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PALE),
        ("LINEBELOW", (0, 0), (-1, 0), .75, RULE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f6faf9")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))


def build_report(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("blocks"), list) or not 1 <= len(payload["blocks"]) <= 30:
        raise ValueError("Дашборд не содержит данных для выгрузки")
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, title="Обзор рынка", author="DeFi OLAP",
                            leftMargin=16 * mm, rightMargin=16 * mm, topMargin=20 * mm, bottomMargin=20 * mm)
    stamp = datetime.now(ZoneInfo("Europe/Moscow")).strftime("%d.%m.%Y %H:%M МСК")
    filters = payload.get("filters", [])
    if not isinstance(filters, list) or len(filters) > 12:
        raise ValueError("Недопустимые фильтры в выгрузке")
    story = [paragraph("Обзор рынка", TITLE), paragraph(f"Сформирован {stamp}", NOTE)]
    for value in filters:
        story.append(paragraph(value, NOTE))
    story.append(Spacer(1, 10))
    cards = []
    for block in payload["blocks"]:
        if not isinstance(block, dict):
            raise ValueError("Недопустимый блок в выгрузке")
        title = block.get("title", "")
        kind = block.get("kind")
        if kind == "metric":
            cards.append([paragraph(title, NOTE), paragraph(block.get("value", ""), VALUE), paragraph(block.get("note", ""), NOTE)])
            if len(cards) < 2:
                continue
        if cards:
            story.append(Table([cards], colWidths=[(doc.width - 12) / len(cards)] * len(cards), style=TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), PALE),
                ("BOX", (0, 0), (-1, -1), .5, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ])))
            cards = []
        if kind == "image":
            story.append(KeepTogether([paragraph(title, HEADING), figure(block.get("image"), doc.width - 12)]))
        elif kind == "table":
            story.extend([paragraph(title, HEADING), report_table(block, doc.width - 12)])
        elif kind == "text":
            story.extend([paragraph(title, HEADING), paragraph(block.get("value", ""))])
        elif kind != "metric":
            raise ValueError("Неподдерживаемый блок в выгрузке")
    if cards:
        story.extend(cards[0])
    doc.build(story, onFirstPage=page_chrome, onLaterPages=page_chrome)
    output.seek(0)
    return output
