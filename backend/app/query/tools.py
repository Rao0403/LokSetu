from __future__ import annotations

from typing import Any

from pydantic import Field, ValidationError

from app.core.text import tokenize
from app.query.models import StrictModel
from app.retrieval.evidence import EvidenceCorpus, EvidenceHit, EvidenceRetriever


class ServiceSearch(StrictModel):
    query: str = Field(min_length=1, max_length=1000)


class EvidenceSearch(StrictModel):
    query: str = Field(min_length=1, max_length=1500)
    service_id: str = Field(min_length=1, max_length=100)
    limit: int = Field(ge=1, le=6)


class EvidenceRead(StrictModel):
    evidence_id: str = Field(min_length=1, max_length=250)


TOOL_TYPES = {"search_services": ServiceSearch, "search_evidence": EvidenceSearch, "read_evidence": EvidenceRead}
DESCRIPTIONS = {
    "search_services": "Find supported government services by the citizen's goal. Returns identity and coverage, not eligibility rules.",
    "search_evidence": "Retrieve approved, current official-source evidence through OpenAI embeddings and Qdrant. Choose a supported service ID first.",
    "read_evidence": "Read a previously retrieved evidence item and its scope limitations. Unknown or stale IDs are rejected.",
}


def tool_schemas() -> list[dict[str, Any]]:
    return [{"type": "function", "name": name, "description": DESCRIPTIONS[name],
             "parameters": schema.model_json_schema(), "strict": True} for name, schema in TOOL_TYPES.items()]


class QueryTools:
    def __init__(self, corpus: EvidenceCorpus, retriever: EvidenceRetriever, service_id: str | None = None):
        self.corpus, self.retriever = corpus, retriever
        self.service_id = service_id
        self.seen: dict[str, EvidenceHit] = {}
        self.embedding_tokens = 0

    @staticmethod
    def model_passage(hit: EvidenceHit) -> dict[str, Any]:
        return {"id": hit.id, "source_id": hit.source_id, "section": hit.section,
                "text": hit.text, "verification_scope": hit.verification_scope}

    def execute(self, name: str, arguments: str, *, timeout: float) -> dict[str, Any]:
        if name not in TOOL_TYPES:
            return {"error": "tool_not_allowed", "message": "Only registered read-only tools may run."}
        try:
            args = TOOL_TYPES[name].model_validate_json(arguments)
        except (ValidationError, ValueError):
            return {"error": "invalid_arguments", "message": "Tool arguments must match the declared schema."}
        if name == "search_services":
            terms = set(tokenize(args.query))
            scored = []
            for service in self.corpus.services.values():
                if self.service_id and service.id != self.service_id:
                    continue
                haystack = set(tokenize(" ".join([service.title, service.state, *service.aliases])))
                score = len(terms & haystack)
                if score:
                    scored.append((score, service))
            return {"services": [service.model_dump() for _, service in sorted(scored, key=lambda item: (-item[0], item[1].id))]}
        if name == "search_evidence":
            if args.service_id not in self.corpus.services:
                return {"error": "unsupported_service", "message": "Choose a service from search_services."}
            if self.service_id and args.service_id != self.service_id:
                return {"error": "unsupported_service", "message": "Search only within the selected service."}
            batch = self.retriever.search(args.query, service_id=args.service_id, limit=args.limit, timeout=timeout)
            hits = [hit for hit in batch.hits if args.service_id in hit.service_ids]
            self.embedding_tokens += batch.embedding_tokens
            evidence = []
            for hit in hits:
                previous = self.seen.get(hit.id)
                if previous and previous.content_sha256 == hit.content_sha256 and previous.text_sha256 == hit.text_sha256:
                    evidence.append({"id": hit.id, "already_returned": True})
                else:
                    evidence.append(self.model_passage(hit))
                self.seen[hit.id] = hit
            return {"evidence": evidence, "service_id": args.service_id}
        current = self.corpus.snapshot()
        previous = self.seen.get(args.evidence_id)
        hit = current.get(args.evidence_id) if previous else None
        if hit is None or hit.text_sha256 != previous.text_sha256 or (self.service_id and self.service_id not in hit.service_ids):
            return {"error": "evidence_unavailable", "message": "Evidence was not retrieved or is no longer current."}
        return {"evidence": self.model_passage(hit)}
