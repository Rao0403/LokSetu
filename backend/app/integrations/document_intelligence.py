"""Local document analysis. Extraction describes what an upload says, never its authenticity."""
from __future__ import annotations

import io
import re
from contextlib import closing
from functools import lru_cache
from threading import Lock

from PIL import Image, ImageOps
from pypdf import PdfReader
from pypdf.errors import PdfReadError
import pypdfium2 as pdfium

from app.core.critical_values import date_value, money, period


FIELD_LABELS = {
    "name": ("student name", "applicant name", "holder name", "name of student", "name"),
    "institution": ("institution", "institute", "college name", "college", "university"),
    "course": ("course name", "course", "programme", "program", "degree"),
    "academic_year": ("academic year", "academic session", "session", "school year"),
    "income_amount": ("annual household income", "annual family income", "annual income", "income amount", "total income"),
    "applicable_period": ("financial year", "applicable period", "income period", "assessment year", "fiscal year"),
    "document_date": ("issue date", "issued on", "date of issue", "document date", "dated", "date"),
    "issuing_authority": ("issuing authority", "issued by", "authority", "issuing office"),
    "jurisdiction": ("jurisdiction", "state", "district"),
    "reference": ("enrolment reference", "enrollment reference", "enrolment number", "enrollment number", "certificate number",
                  "certificate reference", "reference number", "reference", "ref no"),
}
REQUIRED = {
    "enrolment": ("name", "institution", "course", "academic_year", "reference"),
    "income": ("name", "income_amount", "applicable_period", "document_date", "issuing_authority"),
    "certificate": ("reference", "document_date", "issuing_authority"),
    "unknown": (),
}
ALIASES = {label: field for field, labels in FIELD_LABELS.items() for label in labels}
COMPACT_ALIASES = {label.replace(" ", ""): name for label, name in ALIASES.items()}
LABEL = re.compile(r"(?i)(?<!\w)(" + "|".join(re.escape(label).replace(r"\ ", r"\s*")
                                             for label in sorted(ALIASES, key=len, reverse=True)) + r")\s*[:：=–-]\s*")
TITLE = re.compile(r"enrol{1,2}ment\s*letter|income\s*(?:proof|statement|certificate)|revenue\s*certificate", re.I)
LIMIT_PAGES = 5
MAX_PIXELS = 12_000_000
OCR_LOCK = Lock()


@lru_cache(maxsize=1)
def ocr_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)


def image_lines(image):
    image = ImageOps.exif_transpose(image)
    if image.width * image.height > MAX_PIXELS:
        raise ValueError("Image dimensions exceed the document limit.")
    image.thumbnail((2000, 2000))
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    with OCR_LOCK:
        rows, _ = ocr_engine()(buffer.getvalue(), use_cls=True)
    return "\n".join(row[1] for row in rows or [] if row[2] >= .65)


def extract_pages(media, content):
    if media != "application/pdf":
        with Image.open(io.BytesIO(content)) as image:
            return [(1, "ocr", image_lines(image))]
    reader = PdfReader(io.BytesIO(content), strict=False)
    if reader.is_encrypted:
        raise ValueError("Encrypted documents require manual review.")
    pages = [(idx, "pdf_text", (page.extract_text(extraction_mode="layout") or "")[:9000])
             for idx, page in enumerate(reader.pages[:LIMIT_PAGES], 1)]
    scanned = [page for page, _, text in pages if len(text.strip()) < 12]
    if scanned:
        with OCR_LOCK:
            with pdfium.PdfDocument(content) as document:
                rasters = {}
                for index in scanned:
                    with closing(document[index - 1]) as page:
                        w, h = page.get_size()
                        if w <= 0 or h <= 0:
                            continue
                        with closing(page.render(scale=min(3, 1800 / max(w, h)))) as bitmap:
                            rasters[index] = bitmap.to_pil().copy()
        pages = [(idx, "ocr", image_lines(rasters[idx])) if idx in rasters else (idx, method, text)
                 for idx, method, text in pages]
    return pages


def kind_from_text(text, seen):
    if re.search(r"\b(?:income|revenue)\s*certificate\b|certificate\s*(?:no|number)", text, re.I):
        return "certificate"
    if re.search(r"enrol{1,2}ment|student admission", text, re.I) or {"institution", "course"} <= seen:
        return "enrolment"
    if re.search(r"income\s*(?:statement|proof|declaration)", text, re.I) or "income_amount" in seen:
        return "income"
    return "unknown"


def normalize_field(name, value):
    if name == "income_amount":
        return money(value)
    if name in {"academic_year", "applicable_period"}:
        return period(value)
    if name == "document_date":
        return date_value(value)
    if name == "reference" and not re.fullmatch(r"[\w][\w./ -]{1,79}", value):
        return None
    return value[:150] if value and len(value) <= 150 and not any(ord(char) < 32 for char in value) else None


def analyse(media, content):
    try:
        pages = extract_pages(media, content)
    except (OSError, ValueError, RuntimeError, ImportError, PdfReadError, Image.DecompressionBombError):
        pages = []
    records = {}
    titles = []
    for page, method, text in pages:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for idx, line in enumerate(lines):
            matches = list(LABEL.finditer(line))
            name = COMPACT_ALIASES.get("".join(line.casefold().rstrip(" :").split()))
            if not matches and name and idx + 1 < len(lines):
                records.setdefault(name, []).append((lines[idx + 1], page, method))
            for pos, match in enumerate(matches):
                raw = line[match.end():matches[pos + 1].start() if pos + 1 < len(matches) else None].strip(" |")
                if not raw and idx + 1 < len(lines):
                    raw = lines[idx + 1]
                records.setdefault(COMPACT_ALIASES["".join(match[1].casefold().split())], []).append((raw, page, method))
            if not matches and len(line) <= 100 and TITLE.search(line):
                titles.append(line)
    kind = kind_from_text("\n".join(text for _, _, text in pages), set(records))
    fields, ambiguous, invalid = {}, [], []
    for field, values in records.items():
        valid = {}
        for raw, page, method in values:
            parsed = normalize_field(field, raw)
            if parsed is not None:
                valid[parsed] = {"value": parsed, "original": raw, "page": page, "method": method}
        if len(valid) == 1:
            fields[field] = next(iter(valid.values()))
        elif valid:
            ambiguous.append(field)
        else:
            invalid.append(field)
    return {"type": kind, "title": titles[0] if titles else None, "fields": fields,
            "missing": [name for name in REQUIRED[kind] if name not in fields and name not in ambiguous + invalid],
            "ambiguous": ambiguous, "unreadable": invalid, "status": "review" if fields else "unreadable"}
