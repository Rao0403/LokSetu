from __future__ import annotations

from typing import Any

from app.core.models import ServiceRecord


def draft_form(service: ServiceRecord, profile: dict[str, Any]) -> dict[str, Any]:
    fields: list[dict[str, Any]] = []
    missing_required: list[str] = []

    for field in service.form_fields:
        source_key = field.profile_key or field.id
        value = profile.get(source_key)
        status = "ready"
        if field.required and (value is None or value == ""):
            status = "missing"
            missing_required.append(field.id)
        fields.append(
            {
                **field.to_dict(),
                "value": value,
                "status": status,
            }
        )

    return {
        "service_id": service.id,
        "service_title": service.title,
        "fields": fields,
        "missing_required": missing_required,
        "ready": not missing_required,
    }


def validate_form(service: ServiceRecord, payload: dict[str, Any]) -> dict[str, Any]:
    missing = []
    for field in service.form_fields:
        value = payload.get(field.id) or payload.get(field.profile_key or field.id)
        if field.required and (value is None or value == ""):
            missing.append(field.id)
    return {
        "service_id": service.id,
        "valid": not missing,
        "missing_required": missing,
    }
