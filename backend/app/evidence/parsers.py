from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from io import BytesIO

from bs4 import BeautifulSoup, NavigableString, Tag
from pypdf import PdfReader


PARSER_VERSION = "1.0.0"


class ManualReviewRequired(ValueError):
    pass


@dataclass(frozen=True)
class ExtractedSection:
    section: str
    text: str
    page: int | None = None


@dataclass(frozen=True)
class ParsedDocument:
    sections: list[ExtractedSection]
    warnings: list[str]

    @property
    def sha256(self) -> str:
        payload = [{"section": item.section, "page": item.page, "text": item.text} for item in self.sections]
        return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def split_text(text: str, size: int = 2000) -> list[str]:
    words = normalize(text).split()
    chunks: list[str] = []
    current: list[str] = []
    length = 0
    for word in words:
        if current and length + len(word) + 1 > size:
            chunks.append(" ".join(current))
            current, length = [], 0
        current.append(word)
        length += len(word) + 1
    if current:
        chunks.append(" ".join(current))
    return chunks


def parse_html(content: bytes) -> ParsedDocument:
    soup = BeautifulSoup(content, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else "Document"
    if re.search(r"access denied|just a moment|security check|verify.*human|request rejected", title, re.I):
        raise ManualReviewRequired("Protected or challenge page requires official handoff")
    for element in soup.select("script, style, noscript, nav, header, footer, input, button, select, textarea, aside, [hidden], [aria-hidden='true']"):
        element.decompose()
    # ASP.NET government pages often wrap their entire public article in a form.
    for form in soup.find_all("form"):
        form.unwrap()
    root = soup.select_one("main, article, #main-content, #mainContent, #content, .entry-content") or soup.body or soup
    sections: list[ExtractedSection] = []
    heading = title

    def visit(node: Tag) -> None:
        nonlocal heading
        if node.name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            heading = normalize(node.get_text(" ", strip=True)) or heading
            return
        if node.name == "table":
            rows = [" | ".join(normalize(cell.get_text(" ", strip=True)) for cell in row.find_all(["th", "td"], recursive=False)) for row in node.find_all("tr")]
            text = "\n".join(row for row in rows if row.strip(" |"))
            if text:
                sections.append(ExtractedSection(heading + " / table", text))
            return
        if node.name in {"p", "li", "dt", "dd", "pre"} and not node.find(["table", "p", "li"]):
            for text in split_text(node.get_text(" ", strip=True)):
                sections.append(ExtractedSection(heading, text))
            return
        for child in node.children:
            if isinstance(child, Tag):
                visit(child)
            elif isinstance(child, NavigableString):
                text = normalize(str(child))
                if text:
                    sections.extend(ExtractedSection(heading, part) for part in split_text(text))

    visit(root)
    if not sections or sum(len(item.text) for item in sections) < 40:
        raise ManualReviewRequired("Page has insufficient public text; review dynamic or protected content manually")
    return ParsedDocument(sections, [])


def parse_pdf(content: bytes) -> ParsedDocument:
    if not content.startswith(b"%PDF-"):
        raise ManualReviewRequired("Response is not a PDF")
    try:
        reader = PdfReader(BytesIO(content), strict=False)
        if reader.is_encrypted:
            raise ManualReviewRequired("Encrypted PDFs require manual review")
        if len(reader.pages) > 200:
            raise ManualReviewRequired("PDF exceeds 200-page parsing limit")
        sections: list[ExtractedSection] = []
        warnings: list[str] = []
        for number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if not text.strip():
                warnings.append(f"Page {number} has no extractable text; OCR/manual review required")
            sections.extend(ExtractedSection(f"Page {number}", part, number) for part in split_text(text))
    except ManualReviewRequired:
        raise
    except Exception as exc:
        raise ManualReviewRequired("PDF could not be parsed; manual review required") from exc
    if not sections:
        raise ManualReviewRequired("Scanned PDF has no extractable text; OCR/manual review required")
    return ParsedDocument(sections, warnings)


def parse_document(content: bytes, media_type: str) -> ParsedDocument:
    if media_type == "application/pdf":
        return parse_pdf(content)
    if media_type in ("text/html", "application/xhtml+xml"):
        return parse_html(content)
    raise ManualReviewRequired("Unsupported source document media type")
