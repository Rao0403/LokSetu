from __future__ import annotations

from app.cases.preparation import form_fields
from app.cases.readiness import service_groups


def service_capabilities(scope, policy, evidence):
    service_id = scope.id
    rules = policy.eligibility.get(service_id, [])
    groups = service_groups(service_id)
    return {
        "version": 1, "service_id": service_id, "jurisdiction": scope.state,
        "guided_case": True, "reviewed_eligibility": bool(rules),
        "document_requirements": bool(groups), "preparation_schema": bool(form_fields(service_id)),
        "document_reuse": False, "simulated_submission": False, "tracking": ["citizen_report"],
        "official_handoff": bool(scope.handoff_urls),
        "current_evidence": any(service_id in hit.service_ids for hit in evidence.values()),
        "current_eligibility_bases": sorted({rule.basis for rule in rules if policy.resolve(rule.basis, evidence, service_id)}),
        "current_document_bases": sorted({group["basis"] for group in groups if policy.resolve(group["basis"], evidence, service_id)}),
        "assessment_scope": policy.assessment_scopes[service_id].model_dump(exclude_none=True) if service_id in policy.assessment_scopes else None,
        "limitations": scope.limitations,
    }
