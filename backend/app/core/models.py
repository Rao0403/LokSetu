from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SourceRef:
    title: str
    url: str
    publisher: str = "Government of India"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SourceRef":
        return cls(
            title=str(data.get("title", "")),
            url=str(data.get("url", "")),
            publisher=str(data.get("publisher", "Government of India")),
        )

    def to_dict(self) -> dict[str, str]:
        return {"title": self.title, "url": self.url, "publisher": self.publisher}


@dataclass(frozen=True)
class FormField:
    id: str
    label: str
    field_type: str = "text"
    required: bool = True
    profile_key: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FormField":
        return cls(
            id=str(data.get("id", "")),
            label=str(data.get("label", "")),
            field_type=str(data.get("type", "text")),
            required=bool(data.get("required", True)),
            profile_key=data.get("profile_key"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "type": self.field_type,
            "required": self.required,
            "profile_key": self.profile_key,
        }


@dataclass(frozen=True)
class ServiceRecord:
    id: str
    title: str
    kind: str
    jurisdiction: str
    state: str | None
    department: str
    summary: str
    tags: list[str]
    eligibility_rules: list[dict[str, Any]]
    required_documents: list[str]
    form_fields: list[FormField]
    source_urls: list[SourceRef]
    apply_url: str
    simulated_status_flow: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ServiceRecord":
        return cls(
            id=str(data["id"]),
            title=str(data["title"]),
            kind=str(data.get("kind", "service")),
            jurisdiction=str(data.get("jurisdiction", "central")),
            state=data.get("state"),
            department=str(data.get("department", "")),
            summary=str(data.get("summary", "")),
            tags=[str(tag) for tag in data.get("tags", [])],
            eligibility_rules=list(data.get("eligibility_rules", [])),
            required_documents=[str(doc) for doc in data.get("required_documents", [])],
            form_fields=[FormField.from_dict(item) for item in data.get("form_fields", [])],
            source_urls=[SourceRef.from_dict(item) for item in data.get("source_urls", [])],
            apply_url=str(data.get("apply_url", "")),
            simulated_status_flow=[str(step) for step in data.get("simulated_status_flow", [])],
        )

    def to_dict(self, score: float | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "kind": self.kind,
            "jurisdiction": self.jurisdiction,
            "state": self.state,
            "department": self.department,
            "summary": self.summary,
            "tags": self.tags,
            "eligibility_rules": self.eligibility_rules,
            "required_documents": self.required_documents,
            "form_fields": [field.to_dict() for field in self.form_fields],
            "source_urls": [source.to_dict() for source in self.source_urls],
            "apply_url": self.apply_url,
            "simulated_status_flow": self.simulated_status_flow,
        }
        if score is not None:
            payload["score"] = round(score, 4)
        return payload

    @property
    def search_text(self) -> str:
        source_text = " ".join(source.title for source in self.source_urls)
        docs = " ".join(self.required_documents)
        fields = " ".join(field.label for field in self.form_fields)
        return " ".join(
            [
                self.title,
                self.kind,
                self.jurisdiction,
                self.state or "",
                self.department,
                self.summary,
                " ".join(self.tags),
                docs,
                fields,
                source_text,
            ]
        )
