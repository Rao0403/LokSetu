from __future__ import annotations

import math
import os
import logging
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from time import perf_counter

from pydantic import BaseModel, ConfigDict, Field


class ProviderUnavailable(RuntimeError):
    pass


class ModelProtocolError(RuntimeError):
    pass


class QuerySettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    model: str = "gpt-6-luna"
    reasoning_effort: Literal["none", "low", "medium", "high"] | None = "low"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = Field(default=1536, ge=1, le=3072)
    max_steps: int = Field(default=8, ge=2, le=8)
    max_tool_calls: int = Field(default=6, ge=1, le=6)
    max_output_tokens: int = Field(default=1800, ge=256, le=4000)
    max_total_tokens: int = Field(default=24000, ge=1000, le=64000)
    timeout_seconds: float = Field(default=60, ge=5, le=120)
    collection_prefix: str = Field(default="loksetu_evidence", pattern=r"^[a-zA-Z0-9_-]{1,48}$")

    @classmethod
    def from_environment(cls) -> "QuerySettings":
        return cls(
            model=os.getenv("LOKSETU_QUERY_MODEL", "gpt-6-luna"),
            reasoning_effort=os.getenv("LOKSETU_QUERY_REASONING_EFFORT", "low") or None,
            embedding_model=os.getenv("LOKSETU_EMBEDDING_MODEL", "text-embedding-3-small"),
            embedding_dimensions=int(os.getenv("LOKSETU_EMBEDDING_DIMENSIONS", "1536")),
            timeout_seconds=float(os.getenv("LOKSETU_QUERY_TIMEOUT_SECONDS", "60")),
            collection_prefix=os.getenv("LOKSETU_EVIDENCE_COLLECTION", "loksetu_evidence"),
        )


@dataclass(frozen=True)
class ModelReply:
    output: list[dict[str, Any]]
    text: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    request_id: str | None = None
    refused: bool = False


@dataclass(frozen=True)
class EmbeddingBatch:
    vectors: list[list[float]]
    tokens: int = 0


class ModelGateway(Protocol):
    def respond(self, *, instructions: str, inputs: list[dict[str, Any]], tools: list[dict[str, Any]], schema: dict[str, Any], require_tool: bool, timeout: float, max_output_tokens: int) -> ModelReply: ...


class EmbeddingGateway(Protocol):
    model: str
    dimensions: int

    def embed(self, texts: list[str], *, timeout: float) -> EmbeddingBatch: ...


OFFICIAL_SEARCH_DOMAINS = ("gov.in", "nic.in")
OFFICIAL_SEARCH_CALLS = 2


def log_usage(operation, model, start, input_tokens=0, output_tokens=0, tools=0, outcome="ok"):
    logging.getLogger("uvicorn.error.loksetu").info(
        "provider operation=%s model=%s outcome=%s duration_ms=%.1f input_tokens=%d output_tokens=%d tools=%d",
        operation, model, outcome, (perf_counter() - start) * 1000, input_tokens, output_tokens, tools)


class OpenAIGateway:
    def __init__(self, settings: QuerySettings, *, client=None):
        self.settings = settings
        self.model = settings.embedding_model
        self.dimensions = settings.embedding_dimensions
        self.owns_client = client is None
        if client is None:
            from openai import OpenAI

            key = os.getenv("OPENAI_API_KEY")
            if not key:
                raise ProviderUnavailable("Set OPENAI_API_KEY in the local environment or .env to enable query assistance.")
            client = OpenAI(api_key=key, max_retries=0, timeout=25)
        self.client = client

    def close(self) -> None:
        if self.owns_client:
            self.client.close()

    def search_official(self, question: str, *, instructions: str, timeout: float) -> ModelReply:
        from openai import APIError

        start = perf_counter()
        try:
            response = self.client.with_options(timeout=max(0.1, min(timeout, 25)), max_retries=0).responses.create(
                model=self.settings.model, instructions=instructions, input=question, store=False,
                tools=[{"type": "web_search", "external_web_access": True, "search_context_size": "low",
                        "filters": {"allowed_domains": list(OFFICIAL_SEARCH_DOMAINS)},
                        "user_location": {"type": "approximate", "country": "IN"}}],
                include=["web_search_call.action.sources"], max_tool_calls=OFFICIAL_SEARCH_CALLS,
                max_output_tokens=min(self.settings.max_output_tokens, 1200),
                **({"reasoning": {"effort": "low"}} if self.settings.reasoning_effort else {}),
            )
        except APIError as exc:
            log_usage("official_search", self.settings.model, start, outcome="unavailable")
            raise ProviderUnavailable("Live official-source search is temporarily unavailable.") from exc
        output = [item.model_dump(mode="json", exclude_none=True) for item in response.output]
        usage = response.usage
        log_usage("official_search", self.settings.model, start, usage.input_tokens if usage else 0,
                  usage.output_tokens if usage else 0, sum(item.get("type") == "web_search_call" for item in output), response.status)
        return ModelReply(output=output, input_tokens=usage.input_tokens if usage else 0,
                          output_tokens=usage.output_tokens if usage else 0,
                          refused=response.status != "completed")

    def respond(self, *, instructions: str, inputs: list[dict[str, Any]], tools: list[dict[str, Any]], schema: dict[str, Any], require_tool: bool, timeout: float, max_output_tokens: int) -> ModelReply:
        from openai import APIError

        start = perf_counter()
        try:
            response = self.client.with_options(timeout=max(0.1, min(timeout, 25)), max_retries=0).responses.create(
                model=self.settings.model, instructions=instructions, input=inputs,
                **({"tools": tools, "tool_choice": "required" if require_tool else "auto", "parallel_tool_calls": False,
                    "include": ["reasoning.encrypted_content"]} if tools else {}),
                text={"format": {"type": "json_schema", "name": "query_answer" if tools else "fact_value", "schema": schema, "strict": True}},
                max_output_tokens=max_output_tokens, store=False,
                **({"reasoning": {"effort": self.settings.reasoning_effort}} if self.settings.reasoning_effort else {}),
            )
        except APIError as exc:
            log_usage("responses", self.settings.model, start, outcome="unavailable")
            # Provider messages can contain request details; expose only a stable error.
            raise ProviderUnavailable("OpenAI could not complete the request. Check credentials, quota, model access, or connectivity.") from exc
        usage = response.usage
        log_usage("responses", self.settings.model, start, usage.input_tokens if usage else 0,
                  usage.output_tokens if usage else 0, outcome=response.status)
        if response.status != "completed":
            raise ModelProtocolError("OpenAI returned an incomplete response")
        output = [item.model_dump(mode="json", exclude_none=True) for item in response.output]
        refused = any(part.get("type") == "refusal" for item in output for part in item.get("content", []))
        return ModelReply(
            output=output, text=response.output_text,
            input_tokens=usage.input_tokens if usage else 0,
            output_tokens=usage.output_tokens if usage else 0,
            request_id=getattr(response, "_request_id", None), refused=refused,
        )

    def embed(self, texts: list[str], *, timeout: float) -> EmbeddingBatch:
        from openai import APIError

        sizes = [len(text.encode("utf-8")) for text in texts]
        if not texts or len(texts) > 128 or sum(sizes) > 200000 or any(not text.strip() or size > 6000 for text, size in zip(texts, sizes)):
            raise ValueError("Embedding inputs must be 1-128 nonempty, bounded evidence strings")
        start = perf_counter()
        try:
            response = self.client.with_options(timeout=max(0.1, min(timeout, 25)), max_retries=0).embeddings.create(
                model=self.model, input=texts, dimensions=self.dimensions, encoding_format="float",
            )
        except APIError as exc:
            log_usage("embeddings", self.model, start, outcome="unavailable")
            raise ProviderUnavailable("OpenAI embeddings are unavailable. Check credentials, quota, or connectivity.") from exc
        items = sorted(response.data, key=lambda item: item.index)
        if [item.index for item in items] != list(range(len(texts))):
            raise ModelProtocolError("Embedding response does not match its inputs")
        vectors = [list(item.embedding) for item in items]
        validate_vectors(vectors, len(texts), self.dimensions)
        tokens = response.usage.total_tokens if response.usage else 0
        log_usage("embeddings", self.model, start, tokens)
        return EmbeddingBatch(vectors, tokens)


def validate_vectors(vectors: list[list[float]], count: int, dimensions: int) -> None:
    if len(vectors) != count or any(
        len(vector) != dimensions or not all(math.isfinite(value) for value in vector)
        or not any(value != 0 for value in vector) for vector in vectors
    ):
        raise ModelProtocolError("Invalid embedding count, dimensions, or values")


@dataclass
class ScriptedGateway:
    """Explicit offline test provider; never selected by production configuration."""

    replies: deque[ModelReply]
    requests: list[dict[str, Any]] = field(default_factory=list)

    def respond(self, **kwargs) -> ModelReply:
        self.requests.append(kwargs)
        if not self.replies:
            raise ModelProtocolError("No scripted reply remains")
        return self.replies.popleft()
