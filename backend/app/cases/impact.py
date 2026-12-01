from __future__ import annotations

from app.cases.policy import confirmed, digest
from app.cases.preparation import preparation_fingerprint
from app.cases.readiness import applicable_groups, readiness_fingerprint


def relevant_bases(case, policy):
    keys = {rule.basis for rule in policy.eligibility.get(case["service_id"], [])}
    keys.update(group["basis"] for group in applicable_groups(case)[0])
    assessment_scope = policy.assessment_scopes.get(case["service_id"])
    year = confirmed(case, "academic_year")
    if assessment_scope and isinstance(year, str) and year in assessment_scope.academic_year_bases:
        keys.add(assessment_scope.academic_year_bases[year])
    if case["service_id"] == "mh-mahadbt-scholarship":
        keys.update(("legacy_scholarship_documents", "legacy_scholarship_limits", "scholarship_route"))
    return sorted(keys)


def capture_policy(case, policy, current):
    sources = {}
    for hit in current.values():
        if case["service_id"] in hit.service_ids:
            sources.setdefault(hit.source_id, []).append({"id": hit.id, "section": hit.section, "text_sha256": hit.text_sha256, "content_sha256": hit.content_sha256})
    return {"policy_version": policy.version, "policy_sha256": policy.fingerprint,
            "requirements_sha256": readiness_fingerprint(), "form_sha256": preparation_fingerprint(),
            "sources": {key: sorted(value, key=lambda item: item["id"]) for key, value in sorted(sources.items())}}


def assess_impact(case, policy, current):
    baseline = case["policy_baseline"]
    observed = capture_policy(case, policy, current)
    changes = []
    if baseline:
        for key, label in (("policy_sha256", "Encoded policy"), ("requirements_sha256", "Preparation requirements"), ("form_sha256", "Preparation sheet")):
            if baseline.get(key) != observed[key]:
                changes.append({"kind": "definition_changed", "label": label, "before": baseline.get(key), "after": observed[key]})
        for source_id in sorted(set(baseline["sources"]) | set(observed["sources"])):
            before, after = baseline["sources"].get(source_id, []), observed["sources"].get(source_id, [])
            if before != after:
                changes.append({"kind": "evidence_unavailable" if not after else "evidence_available" if not before else "evidence_revision_changed",
                                "label": source_id, "before": before, "after": after})
    unresolved = [key for key in relevant_bases(case, policy) if policy.resolve(key, current, case["service_id"]) is None]
    return {"status": "needs_review" if changes else "evidence_gaps" if unresolved else "no_observed_change" if baseline else "baseline_not_saved",
            "changes": changes, "unresolved_bases": unresolved, "observed": observed,
            "observed_sha256": digest(observed), "baseline_saved": bool(baseline),
            "scope": "Checked against currently published local evidence when the case is opened or refreshed. This is not continuous website monitoring. Acknowledging changes does not approve new rules or resolve evidence gaps."}
