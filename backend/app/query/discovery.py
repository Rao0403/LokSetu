from __future__ import annotations

from app.core.text import expanded_terms, normalize_text
from app.core.districts import KARNATAKA_DISTRICTS, question_district
from app.core.locales import Locale, localize, search_text
from app.query.workflow import redact
from app.retrieval.evidence import EvidenceCorpus


# State names are matched on word boundaries so a word such as "application" cannot supply a jurisdiction.
JURISDICTIONS = (
    "andaman and nicobar islands", "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chandigarh",
    "chhattisgarh", "dadra and nagar haveli", "daman and diu", "delhi", "goa", "gujarat", "haryana",
    "himachal pradesh", "jammu and kashmir", "jharkhand", "karnataka", "kerala", "ladakh", "lakshadweep",
    "madhya pradesh", "maharashtra", "manipur", "meghalaya", "mizoram", "nagaland", "odisha", "puducherry",
    "punjab", "rajasthan", "sikkim", "tamil nadu", "telangana", "tripura", "uttar pradesh", "uttarakhand", "west bengal",
)


def discover_services(goal: str, corpus: EvidenceCorpus, locale: Locale = "en") -> dict:
    safe_goal = redact(goal.strip())
    original = f" {normalize_text(safe_goal)} "
    normalized = f" {search_text(safe_goal)} "
    terms = set(expanded_terms(safe_goal))
    locations = {name for name in JURISDICTIONS if f" {name} " in normalized or name in terms}
    excluded = {name for name in locations if any(f" {phrase} {name} " in normalized
                                                   for phrase in ("outside", "not in", "not from", "other than"))}
    locations -= excluded
    if not locations and "karnataka" not in excluded and question_district(normalized, None) in KARNATAKA_DISTRICTS:
        locations.add("karnataka")
    ambiguous_location = len(locations) > 1
    allowed = [service for service in corpus.services.values() if service.state == "India" or (
        not ambiguous_location and normalize_text(service.state) not in excluded
        and (not locations or normalize_text(service.state) in locations)
    )]

    ranked = []
    for service in allowed:
        details = service.discovery
        if details is None:
            continue
        if details.excludes(original) or details.excludes(normalized):
            continue
        matches = {phrase for raw in details.phrases if (phrase := normalize_text(raw)) and f" {phrase} " in normalized}
        if matches:
            ranked.append((max(len(phrase.split()) for phrase in matches), len(matches), service))
    if not ranked:
        if ambiguous_location:
            return {"candidates": [], "message": localize("Which state should the service cover? Try your goal again with one state.", locale)}
        local = [service for service in allowed if service.state != "India"]
        if (locations or excluded) and not local:
            return {"candidates": [], "message": localize("No supported service matched this goal. Use the official portal for the state in your goal.", locale)}
        return {"candidates": [], "message": localize("No supported service matched this goal. Try including the scheme name or the service you need.", locale)}

    current = list(corpus.snapshot().values())
    candidates = []
    for _, _, service in sorted(ranked, key=lambda item: (-item[0], -item[1], item[2].id))[:3]:
        details = service.discovery
        evidence = next((hit for hit in current if service.id in hit.service_ids and hit.source_id == details.source_id
                         and hit.section == details.section), None)
        candidates.append({"id": service.id, "title": service.title, "state": service.state, "department": details.department,
                           "reason": details.reason, "limitations": service.limitations, "portal_urls": service.handoff_urls,
                           "evidence": {"text": evidence.text, "title": evidence.title, "url": evidence.url,
                                        "section": evidence.section, "verified_at": evidence.verified_at} if evidence else None})
    return {"candidates": candidates, "message": None}
