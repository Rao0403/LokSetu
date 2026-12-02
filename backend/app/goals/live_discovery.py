"""Build public service options from validated, cited service descriptions."""
from __future__ import annotations

import re

from app.core.text import normalize_text
from app.query.official import official_url


FIELDS = ("SERVICE", "AUTHORITY", "JURISDICTION", "PURPOSE", "RELEVANCE", "CONDITIONS", "MISSING", "DOCUMENTS", "ROUTE")
HEADER = re.compile(r"(?:^|\s*\|\s*)(" + "|".join(FIELDS) + r"):\s*", re.I)


def identity(title):
    normalized = normalize_text(title)
    return " ".join(re.sub(r"\b(?:scheme|yojana|programme|program)\b", "", normalized).split())


def official_candidates(result, existing):
    citations = {source["number"]: source for source in result["citations"] if official_url(source["url"])}
    known = {identity(item["title"]) for item in existing if item.get("source") == "reviewed_catalog"}
    known_urls = {url for item in existing for url in item["urls"]}
    known_programmes = {(identity(item["title"]), normalize_text(item.get("jurisdiction", ""))) for item in existing
                        if item.get("source") == "live_official" and item.get("match_status") == "potential_service"}
    candidates = {}
    for block in result["answer_blocks"]:
        sources = [citations[number] for number in block["citation_numbers"] if number in citations]
        if not sources:
            continue
        text = block["text"]
        spans = list(HEADER.finditer(text))
        fields = {span[1].upper(): text[span.end():spans[pos + 1].start() if pos + 1 < len(spans) else None].strip()
                  for pos, span in enumerate(spans)}
        title = fields.get("SERVICE", "")
        if not title or len(title) > 140 or not text.upper().startswith("SERVICE:"):
            # A cited answer without an identified service remains a guidance handoff.
            title, record_type = "Official guidance to review", "guidance_only"
            sources = [source for source in sources if source["url"] not in known_urls]
            if not sources:
                continue
        else:
            record_type = "potential_service"
            if identity(title) in known:
                continue
        key = (identity(title), normalize_text(fields.get("JURISDICTION", "")), record_type)
        if record_type == "potential_service" and key[:2] in known_programmes:
            continue
        if key not in candidates and len(candidates) == 3:
            continue
        card = candidates.setdefault(key, {
            "id": f"source-{len(existing) + len(candidates)}", "title": title, "source": "live_official",
            "match_status": record_type, "verification_status": "official_verification_required",
            "urls": [], "guidance": [], "official_sources": [], "retrieved_at": sources[0]["retrieved_at"],
            "capabilities": {"official_handoff": True},
            **{field.lower(): fields[field][:500] for field in FIELDS[1:] if fields.get(field)},
        })
        if record_type == "guidance_only" and text not in card["guidance"]:
            card["guidance"].append(text)
        if record_type == "potential_service":
            for field in FIELDS[1:]:
                if fields.get(field):
                    card.setdefault(field.lower(), fields[field][:500])
        for source in sources:
            if source["url"] not in card["urls"]:
                card["urls"].append(source["url"])
                card["official_sources"].append(source)
    return list(candidates.values())
