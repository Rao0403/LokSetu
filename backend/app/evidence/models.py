from __future__ import annotations

import re
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


SCHEMA_VERSION = "1.0"
IDENTIFIER = r"^[a-z0-9][a-z0-9._-]+$"
SHA256 = r"^[a-f0-9]{64}$"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class EvidenceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)
    schema_version: str = SCHEMA_VERSION

    @field_validator("schema_version")
    @classmethod
    def supported_version(cls, value: str) -> str:
        if value != SCHEMA_VERSION:
            raise ValueError("Unsupported evidence schema version")
        return value


class AccessMode(str, Enum):
    FETCH = "fetch"
    MANUAL = "manual_review"
    PERMISSION = "permission_required"
    HANDOFF = "official_handoff"


class ReviewStatus(str, Enum):
    PENDING = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class SourceSpec(EvidenceModel):
    id: str = Field(pattern=IDENTIFIER)
    title: str = Field(min_length=1)
    url: str
    publisher: str = Field(min_length=1)
    service_ids: list[str] = Field(min_length=1)
    jurisdiction: str
    state: str | None = None
    language: str = "en"
    allowed_hosts: list[str] = Field(min_length=1)
    access_mode: AccessMode = AccessMode.MANUAL
    policy_url: str | None = None
    policy_checked_on: date | None = None
    policy_notes: str = "Access and reuse require review."
    reuse_allowed: bool = False
    factual_notes_allowed: bool = False
    permission_reference: str | None = None
    refresh_hours: int = Field(default=168, ge=1, le=8760)
    minimum_interval_seconds: float = Field(default=2, ge=1, le=60)
    scope_notes: str = ""

    @model_validator(mode="after")
    def validate_access(self) -> "SourceSpec":
        parts = urlsplit(self.url)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.port:
            raise ValueError("Sources must use HTTPS without credentials or custom ports")
        if parts.hostname not in self.allowed_hosts:
            raise ValueError("Source host must be explicitly allow-listed")
        for host in self.allowed_hosts:
            if not re.fullmatch(r"[a-z0-9.-]+", host) or not host.endswith((".gov.in", ".nic.in")):
                raise ValueError("Only explicitly listed official government hosts are supported")
        if self.access_mode == AccessMode.FETCH and not (
            self.reuse_allowed and self.policy_url and self.policy_checked_on
        ):
            raise ValueError("Fetching requires a reviewed access/reuse policy")
        return self


class SourceRegistry(EvidenceModel):
    version: str
    reviewed_on: date
    sources: list[SourceSpec]

    @model_validator(mode="after")
    def unique_ids(self) -> "SourceRegistry":
        ids = [item.id for item in self.sources]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate evidence source ID")
        return self


class EvidenceChunk(EvidenceModel):
    id: str = Field(pattern=IDENTIFIER)
    document_id: str = Field(pattern=IDENTIFIER)
    source_id: str = Field(pattern=IDENTIFIER)
    service_ids: list[str]
    section: str
    page: int | None = Field(default=None, ge=1)
    ordinal: int = Field(ge=0)
    language: str
    text: str = Field(min_length=1)
    text_sha256: str = Field(pattern=SHA256)
    review_status: ReviewStatus = ReviewStatus.PENDING


class NoteSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    section: str = Field(min_length=1)
    text: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)


class SourceDocument(EvidenceModel):
    id: str = Field(pattern=IDENTIFIER)
    source_id: str = Field(pattern=IDENTIFIER)
    url: str
    final_url: str
    publisher: str
    jurisdiction: str
    state: str | None = None
    service_ids: list[str]
    language: str
    fetched_at: datetime
    checked_at: datetime
    published_on: date | None = None
    effective_on: date | None = None
    content_sha256: str = Field(pattern=SHA256)
    extracted_sha256: str = Field(pattern=SHA256)
    raw_object_uri: str
    media_type: str
    parser_version: str
    capture_method: str = Field(default="http", pattern=r"^(http|manual_note)$")
    verification_scope: str = "Downloaded source bytes; policy facts require review."
    etag: str | None = None
    last_modified: str | None = None
    review_status: ReviewStatus = ReviewStatus.PENDING
    warnings: list[str] = Field(default_factory=list)

    @field_validator("fetched_at", "checked_at")
    @classmethod
    def aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Evidence timestamps require a timezone")
        return value


class EvidenceReview(EvidenceModel):
    id: str
    document_id: str
    content_sha256: str = Field(pattern=SHA256)
    decision: ReviewStatus
    reviewer: str = Field(min_length=3, max_length=120)
    review_method: str = Field(pattern=r"^(human|assisted)$")
    notes: str = Field(min_length=10, max_length=4000)
    reviewed_at: datetime

    @field_validator("reviewed_at")
    @classmethod
    def valid_review_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value > now_utc():
            raise ValueError("Review time must be timezone-aware and not in the future")
        return value


class RefreshAttempt(EvidenceModel):
    source_id: str
    started_at: datetime
    finished_at: datetime | None = None
    result: dict[str, Any] | None = None
    retry_at: datetime | None = None


class RefreshJob(EvidenceModel):
    id: str
    source_ids: list[str]
    status: str = Field(pattern=r"^(queued|running|completed|failed)$")
    created_at: datetime
    finished_at: datetime | None = None
    run_after: datetime | None = None
    attempts: list[RefreshAttempt] = Field(default_factory=list)
    results: list[dict[str, Any]] = Field(default_factory=list)


class EvidenceReviewTask(EvidenceModel):
    id: str
    source_id: str
    kind: str = Field(pattern=r"^(source_recheck|document_review|access_review)$")
    status: str = Field(default="open", pattern=r"^(open|completed|superseded)$")
    document_id: str | None = None
    checked_after: datetime | None = None
    created_at: datetime
    finished_at: datetime | None = None
    decision: str | None = None


class PublishedEvidence(EvidenceModel):
    version: str
    exported_at: datetime
    registry_sha256: str = Field(pattern=SHA256)
    documents: list[SourceDocument]
    chunks: list[EvidenceChunk]
    reviews: list[EvidenceReview]
    source_checks: dict[str, datetime] = Field(default_factory=dict)


def document_matches_source(document: SourceDocument, source: SourceSpec) -> bool:
    final = urlsplit(document.final_url)
    valid_final = (
        final.scheme == "https" and final.hostname in source.allowed_hosts
        and not final.username and not final.password and not final.port
    )
    return bool(
        document.source_id == source.id and document.url == source.url and valid_final
        and document.publisher == source.publisher and document.jurisdiction == source.jurisdiction
        and document.state == source.state and document.service_ids == source.service_ids
        and (document.capture_method != "manual_note" or document.final_url == source.url)
        and (document.capture_method != "http" or document.language == source.language)
    )
