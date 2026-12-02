from __future__ import annotations

import io
import os
import re
from functools import lru_cache
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer


@lru_cache(maxsize=1)
def packet_fonts():
    paths = [
        os.getenv("LOKSETU_PDF_FONT"),
        str(Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / "Nirmala.ttc"),
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansKannada-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    fonts = []
    for path in paths:
        if path and Path(path).is_file():
            try:
                font = TTFont(f"LokSetuUnicode{len(fonts)}", path, shapable=True)
                pdfmetrics.registerFont(font)
                fonts.append(font)
            except (ValueError, OSError):
                continue
    return fonts


def rendered_text(value):
    # Span a whole word so Indic combining characters stay available to the shaping engine.
    chunks = re.split(r"(\s+)", str(value))
    out = []
    fonts = packet_fonts()
    for word in chunks:
        safe = escape(word)
        if any(ord(char) > 255 for char in word):
            font = next((font for font in fonts if all(ord(char) in font.face.charWidths for char in word)), None)
            safe = f'<font name="{font.fontName}">{safe}</font>' if font else escape("[see JSON for original text]")
        out.append(safe)
    return "".join(out)


def preparation_pdf(packet):
    buffer = io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=48, rightMargin=48, topMargin=50, bottomMargin=48,
                                 title="LokSetu application preparation")
    ink, accent = colors.HexColor("#14343D"), colors.HexColor("#056A69")
    title = ParagraphStyle("Title", fontName="Helvetica-Bold", fontSize=24, textColor=ink, leading=29, spaceAfter=12)
    heading = ParagraphStyle("Section", fontName="Helvetica-Bold", fontSize=13, leading=18, textColor=accent, spaceAfter=5)
    body = ParagraphStyle("Body", fontName="Helvetica", fontSize=10, leading=15, alignment=TA_LEFT,
                          textColor=ink, spaceAfter=4, shaping=True)
    flow = [Paragraph("LokSetu | Application preparation", title), Paragraph(rendered_text(packet["service"]), heading)]

    def text(value):
        return Paragraph(rendered_text(value), body)

    def section(name, entries):
        entries = list(entries)
        if entries:
            flow.append(Spacer(1, 10))
            flow.append(KeepTogether([Paragraph(name, heading), entries[0]]))
            flow.extend(entries[1:])

    def link(url, label):
        parts = urlsplit(url)
        if parts.scheme not in {"https", "http"} or not parts.hostname:
            return text(label)
        safe = escape(url, quote=True)
        return Paragraph(f'<a href="{safe}" color="#056A69">{rendered_text(label)}</a> — {escape(url)}', body)

    flow.extend([text("Preparation only. LokSetu has not submitted a government application."),
                 text(f"{'Citizen-reviewed preparation' if packet['review_valid'] else 'Working draft — review needed'}"
                      f" | Case revision {packet['case_revision']} | {packet['prepared_at'][:10]}")])
    section("Citizen objective", [text(packet["objective"])])
    section("Confirmed information", (
        text(f"{key.replace('_', ' ').capitalize()}: {fact['value']}")
        for key, fact in packet["user_statements"].items() if fact.get("confirmed")
    ))
    section("Preparation details", [
        text(f"{key.replace('_', ' ').capitalize()}: {value}") for key, value in packet["fields"].items() if value
    ])
    eligibility = packet["eligibility"]
    section("Preliminary assessment", [text(eligibility.get("scope", "")), *(
        text(f"{item['label']}: {item['status'].replace('_', ' ')}. {item['reason']}")
        for item in eligibility["checks"]
    )])
    readiness = packet["readiness"]
    section("Documents and availability", [text(readiness["scope"]), *(
        text(f"{item['label']}: {item['status'].replace('_', ' ')}. Options: "
             + ", ".join(option["label"] for option in item["options"])) for item in readiness["requirements"]
    )])
    section("Outstanding information and next steps", [
        *(text("Preparation field needed: " + key.replace("_", " ")) for key in packet["missing_fields"]),
        *(text(item) for item in readiness["blockers"]),
        *(text(item) for item in packet["next_actions"]),
    ])
    section("Official handoff", [text(packet["handoff"]["instructions"]), *(
        link(item["url"], item["label"]) for item in packet["handoff"]["links"]
    )])
    sources = {}
    for item in eligibility["checks"] + readiness["requirements"]:
        if item.get("evidence"):
            hit = item["evidence"]
            sources[(hit["url"], hit["section"])] = hit["title"]
    section("Supporting evidence and scope", [*(link(url, f"{name} | {part}") for (url, part), name in sources.items()),
                                             *(text(line) for line in packet["limitations"])])

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.setFillColor(accent)
        canvas.drawString(48, 29, "LokSetu | Private preparation copy")
        canvas.drawRightString(A4[0] - 48, 29, str(doc.page))

    document.build(flow, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
