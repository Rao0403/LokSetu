from __future__ import annotations

import json
from uuid import uuid4

from pydantic import ValidationError

from app.cases.fact_assistance import FactExtractor, local_fact, next_fact_question
from app.cases.impact import assess_impact, capture_policy
from app.cases.models import CreateCase, DocumentUpdate, DraftUpdate, FactDecision, FactProposalRequest, FactUpdate, RefreshTracking, ReportStatus, ReuseFact, TrackingAuthorizationRequest, TrackingConsentRequest
from app.cases.policy import assess_eligibility, digest, load_policy
from app.cases.preparation import preparation_handoff, preparation_view, validate_changes
from app.cases.readiness import DOCUMENTS, assess_readiness
from app.cases.store import CaseAccess, CaseConflict, CaseStore
from app.cases.tracking import ProviderStatus, SimulatedCaseTracking, TrackingUnavailable, UnavailableGovernmentTracking, append_observation, status_actions, tracking_view
from app.cases.tracking_authority import PURPOSE, SCOPE, TrackingAuthority
from app.core.accounts import Account
from app.core.districts import DISTRICTS, KARNATAKA_DISTRICTS, district_name
from app.core.locales import search_text
from app.db.sqlite import utc_now
from app.llm.gateway import ProviderUnavailable
from app.query.workflow import redact
from app.retrieval.evidence import EvidenceCorpus


REUSABLE_DISTRICTS = {"Maharashtra": DISTRICTS, "Karnataka": KARNATAKA_DISTRICTS}


class CaseService:
    def __init__(self, store: CaseStore, corpus: EvidenceCorpus, policy_loader=load_policy, approved_tracking=None,
                 *, fact_extractor: FactExtractor | None = None):
        self.store, self.corpus = store, corpus
        self.policy_loader = policy_loader
        self.approved_tracking = approved_tracking or UnavailableGovernmentTracking()
        self.simulated_tracking = SimulatedCaseTracking()
        self.tracking_authority = TrackingAuthority(store)
        self.fact_extractor = fact_extractor

    def create(self, request: CreateCase, owner: Account | None = None) -> dict:
        if request.service_id not in self.corpus.services:
            raise ValueError("Choose a supported service")
        if not request.goal.strip():
            raise ValueError("Enter the purpose of this case")
        baseline = capture_policy({"service_id": request.service_id}, self.policy_loader(), self.corpus.snapshot())
        case, token = self.store.create(request.service_id, redact(request.goal.strip()), baseline, owner)
        return {"case": self.view(case, owner or token), **({"access_token": token} if token else {})}

    def get(self, case_id: str, token: CaseAccess) -> dict:
        return self.view(self.store.get(case_id, token), token)

    def refresh_notices(self, *, owner: Account | None = None, after: int = 0) -> int:
        def inspector():
            policy, current = self.policy_loader(), self.corpus.snapshot()

            def inspect(case):
                if case["service_id"] not in self.corpus.services:
                    return None, False
                impact = assess_impact(case, policy, current)
                changes = impact["changes"]
                notice = {"observed_sha256": impact["observed_sha256"], "change_count": len(changes),
                          "detected_at": utc_now(), "next_action": "Review policy and evidence changes."} if changes else None
                draft = case["draft"] or {}
                invalidate = (draft.get("status") == "reviewed" and draft.get("reviewed_revision") and draft.get("review_sha256")
                              and not preparation_view(case, policy, current)["review_valid"])
                return notice, invalidate

            return inspect

        return self.store.reconcile_notices(inspector, owner=owner, after=after)

    def view(self, case: dict, token: CaseAccess | None = None) -> dict:
        service = self.corpus.services[case["service_id"]]
        current = self.corpus.snapshot()
        policy = self.policy_loader()
        eligibility = assess_eligibility(case, policy, current)
        readiness = assess_readiness(case, policy, current)
        preparation = preparation_view(case, policy, current)
        impact = assess_impact(case, policy, current)
        applicability = eligibility["applicability"]
        if applicability and applicability["academic_year"] == "2026-27" and "scholarship_route" in policy.bases:
            route = policy.resolve("scholarship_route", current, case["service_id"])
            if route and "2026-27" in route.text:
                applicability["handoff_url"] = next((url for url in service.handoff_urls if url in route.text), None)
        preparation["handoff"] = preparation_handoff(case["service_id"], service.handoff_urls, applicability, readiness["scope"])
        for item in impact["changes"]:
            source = self.corpus.sources.get(item["label"])
            if source:
                item["label"], item["url"] = source.title, source.url
        evidence = [{**item, "current": item["id"] in current and current[item["id"]].text_sha256 == item["text_sha256"]}
                    for item in case["evidence"]]
        actions = ["Confirm: " + item["label"] for item in eligibility["checks"] if item["actual"] is None]
        if any(item["evidence"] is None for item in eligibility["checks"]):
            actions.append("Current evidence needs review before the affected conditions can be assessed.")
        if eligibility["comparison_status"] == "conditions_not_met":
            actions.append("Review the unmet published conditions; correct any inaccurate statements.")
        if applicability and applicability["status"] == "official_verification_required":
            actions.append(applicability["explanation"])
        actions.extend(readiness["blockers"])
        if impact["changes"]:
            actions.insert(0, "Review changes in the policy or evidence affecting this case.")
        elif not impact["baseline_saved"]:
            actions.insert(0, "Save a policy baseline so future source changes can be compared.")
        actions = status_actions(case) + actions
        if preparation["missing_fields"]:
            missing = set(preparation["missing_fields"])
            actions.append("Complete these preparation fields: " + ", ".join(field["label"] for field in preparation["fields"] if field["id"] in missing))
        elif not preparation["review_valid"]:
            actions.append("Review the current preparation sheet and unresolved official requirements.")
        public_case = {**case}
        pending = public_case.pop("pending_fact", None)
        public_case.pop("case_notice", None)
        tracking = tracking_view(case, self.approved_tracking)
        if isinstance(token, Account):
            tracking["approved_api_available"] = tracking["approved_api_available"] and bool(getattr(self.approved_tracking, "provider_id", None))
            tracking["data_access"] = self.tracking_authority.list(case["id"], token)
            if tracking["approved_api_available"]:
                tracking["approved_request"] = {"destination": self.approved_tracking.provider_name, "purpose": PURPOSE,
                                                "scope": SCOPE, "service_id": case["service_id"]}
        question = None if pending else next_fact_question(case, policy)
        reuse = None
        if question and question["field"] in {"resident_state", "district"} and isinstance(token, Account) and token.role == "citizen":
            with self.store.database.session() as conn:
                reuse = self._location_suggestion(conn, token, case, question["field"])
        return {**public_case, "evidence": evidence, "service_title": service.title, "eligibility": eligibility, "readiness": readiness, "preparation": preparation,
                "fact_assistance": {"question": question, "proposal": pending, **({"reuse": reuse} if reuse else {}),
                                    "model_available": self.fact_extractor is not None},
                "policy_impact": impact, "tracking_view": tracking,
                "events": self.store.events(case["id"], token) if token else [],
                "limitations": service.limitations, "handoff_urls": service.handoff_urls,
                "next_actions": actions or ["Review the service requirements and prepare your next step."]}

    def save_assessment(self, case_id: str, token: CaseAccess, revision: int) -> dict:
        def change(case):
            assessment = assess_eligibility(case, self.policy_loader(), self.corpus.snapshot())
            case["assessments"] = (case["assessments"] + [{**assessment, "created_at": utc_now(), "case_revision": case["revision"]}])[-20:]
        return self.view(self.store.mutate(case_id, token, revision, "eligibility_assessed", change), token)

    def update_document(self, case_id: str, token: CaseAccess, request: DocumentUpdate) -> dict:
        if request.document_type not in DOCUMENTS:
            raise ValueError("Unsupported preparation document")
        def change(case):
            allowed = {option for group in assess_readiness(case, self.policy_loader(), self.corpus.snapshot())["requirements"] for option in group["alternatives"]}
            if request.document_type not in allowed:
                raise ValueError("This document does not belong to the current case checklist")
            case["documents"][request.document_type] = {"available": request.available, "note": redact(request.note),
                "origin": "user_reported", "updated_at": utc_now()}
            if case["draft"]:
                case["draft"]["reviewed_revision"] = None
        return self.view(self.store.mutate(case_id, token, request.expected_revision, "document_reported", change, {"document_type": request.document_type}), token)

    def create_prerequisite(self, case_id: str, token: CaseAccess, revision: int) -> dict:
        case = self.store.get(case_id, token)
        readiness = assess_readiness(case, self.policy_loader(), self.corpus.snapshot())
        if not any(item["evidence"] for item in readiness["dependencies"]):
            raise ValueError("Current reviewed evidence is required to establish this preparation relationship")
        baseline = capture_policy({"service_id": "mh-income-certificate"}, self.policy_loader(), self.corpus.snapshot())
        parent, child, child_token = self.store.create_income_prerequisite(case_id, token, revision, baseline)
        return {"case": self.view(parent, token), "prerequisite": {
            "case": self.view(child, child_token or token), **({"access_token": child_token} if child_token else {})}}

    def save_draft(self, case_id: str, token: CaseAccess, request: DraftUpdate) -> dict:
        def change(case):
            validate_changes(case["service_id"], request.fields)
            previous = case["draft"] or {"fields": {}, "version": 0, "history": []}
            if previous.get("status") == "paused":
                raise ValueError("Resume preparation before editing the sheet")
            history = previous.get("history", [])
            if previous["version"]:
                history = (history + [{"version": previous["version"], "fields": previous["fields"], "updated_at": previous["updated_at"]}])[-20:]
            fields = {**previous["fields"], **{key: value.strip() for key, value in request.fields.items()}}
            case["draft"] = {"fields": fields, "version": previous["version"] + 1, "history": history,
                "updated_at": utc_now(), "status": "editing", "reviewed_revision": None, "review_sha256": None}
        return self.view(self.store.mutate(case_id, token, request.expected_revision, "draft_saved", change, {"fields": sorted(request.fields)}), token)

    def review_draft(self, case_id: str, token: CaseAccess, revision: int, expected_input_sha256: str | None = None) -> dict:
        def change(case):
            preparation = preparation_view(case, self.policy_loader(), self.corpus.snapshot())
            if not case["draft"] or preparation["missing_fields"] or case["draft"]["status"] == "paused":
                raise ValueError("Complete the preparation fields before reviewing the sheet")
            if expected_input_sha256 is not None and expected_input_sha256 != preparation["input_sha256"]:
                raise CaseConflict("The preparation evidence or requirements changed. Refresh the case and review the updated sheet.")
            case["draft"].update({"reviewed_revision": case["revision"] + 1, "review_sha256": preparation["input_sha256"],
                                  "review_schema": 2, "status": "reviewed", "reviewed_at": utc_now()})
        return self.view(self.store.mutate(case_id, token, revision, "draft_reviewed", change), token)

    def pause_draft(self, case_id: str, token: CaseAccess, revision: int, resume=False) -> dict:
        def change(case):
            if not case["draft"]:
                raise ValueError("Save a preparation sheet first")
            case["draft"]["status"] = "editing" if resume else "paused"
        return self.view(self.store.mutate(case_id, token, revision, "draft_resumed" if resume else "draft_paused", change), token)

    def preparation_packet(self, case_id: str, token: CaseAccess, *, allow_draft=False) -> dict:
        case = self.get(case_id, token)
        preparation = case["preparation"]
        if not preparation["review_valid"] and not allow_draft:
            raise CaseConflict("Review the current preparation sheet before downloading it. Facts, documents or policy may have changed.")
        kind = "citizen_reviewed_preparation_only" if preparation["review_valid"] else "working_preparation_draft"
        return {"kind": kind, "case_id": case_id, "case_revision": case["revision"],
                "service": case["service_title"], "prepared_at": utc_now(), "fields": preparation["values"],
                "objective": case["goal"], "review_valid": preparation["review_valid"],
                "missing_fields": preparation["missing_fields"], "next_actions": case["next_actions"],
                "sheet_version": preparation["version"],
                "confirmed_case_fields": [field for field in preparation["case_fields"] if field["value"] is not None],
                "field_provenance": preparation["field_provenance"], "handoff": preparation["handoff"],
                "user_statements": case["facts"], "reported_documents": case["documents"],
                "eligibility": case["eligibility"], "readiness": case["readiness"], "policy_impact": case["policy_impact"],
                "tracking": case["tracking_view"],
                "official_portals": case["handoff_urls"], "limitations": case["limitations"] + [preparation["scope"]],
                "submitted_to_government": False}

    def review_policy(self, case_id: str, token: CaseAccess, revision: int, expected_observed_sha256: str | None = None) -> dict:
        def change(case):
            policy, current = self.policy_loader(), self.corpus.snapshot()
            impact = assess_impact(case, policy, current)
            if expected_observed_sha256 is not None and expected_observed_sha256 != impact["observed_sha256"]:
                raise CaseConflict("Policy or evidence changed again. Refresh the case before acknowledging it.")
            case["impact_reviews"] = (case["impact_reviews"] + [{"created_at": utc_now(), "changes": impact["changes"],
                "unresolved_bases": impact["unresolved_bases"], "previous_baseline": case["policy_baseline"]}])[-20:]
            case["policy_baseline"] = impact["observed"]
            case.pop("case_notice", None)
        return self.view(self.store.mutate(case_id, token, revision, "policy_changes_acknowledged", change), token)

    def report_status(self, case_id: str, token: CaseAccess, request: ReportStatus) -> dict:
        if not request.reference.strip():
            raise ValueError("Enter the application reference from your receipt")
        def change(case):
            self._check_reference(case, request.reference.strip())
            append_observation(case, {"id": uuid4().hex, "origin": "user_reported", "provider": "Citizen report; not independently verified",
                "reference": request.reference.strip(), "status": request.status, "note": redact(request.note),
                "observed_at": request.observed_at, "recorded_at": utc_now()})
        return self.view(self.store.mutate(case_id, token, request.expected_revision, "tracking_status_reported", change), token)

    def _approved_reference(self, case, reference, adapter, *, require_provider_id: bool):
        if not adapter.available or (require_provider_id and not getattr(adapter, "provider_id", None)):
            raise TrackingUnavailable("No approved government tracking integration is configured. Record your own status or use the local simulation.")
        reference = (reference or "").strip()
        if not reference:
            raise ValueError("An official application reference is required")
        self._check_reference(case, reference)
        return reference

    def grant_tracking_consent(self, case_id: str, actor: Account, request: TrackingConsentRequest) -> dict:
        adapter = self.approved_tracking
        reference = self._approved_reference(self.store.get(case_id, actor), request.reference, adapter, require_provider_id=True)
        consent = self.tracking_authority.grant(case_id, actor, request.expected_revision, adapter, reference)
        return {"consent": consent, "case": self.get(case_id, actor)}

    def authorize_tracking(self, case_id: str, actor: Account, request: TrackingAuthorizationRequest) -> dict:
        adapter = self.approved_tracking
        reference = self._approved_reference(self.store.get(case_id, actor), request.reference, adapter, require_provider_id=True)
        return self.tracking_authority.authorize(case_id, actor, request.expected_revision, adapter, reference, request.consent_id)

    def revoke_tracking_consent(self, case_id: str, actor: Account, consent_id: str) -> dict:
        self.tracking_authority.revoke(case_id, actor, consent_id)
        return self.get(case_id, actor)

    def refresh_tracking(self, case_id: str, token: CaseAccess, request: RefreshTracking, *, timeout: float = 15) -> dict:
        case = self.store.get(case_id, token)
        if case["revision"] != request.expected_revision:
            raise CaseConflict("This case changed. Refresh it before saving again.")
        if request.mode == "approved_api":
            adapter = self.approved_tracking
            reference = self._approved_reference(case, request.reference, adapter, require_provider_id=isinstance(token, Account))
            if isinstance(token, Account):
                self.tracking_authority.consume(case_id, token, request.expected_revision,
                                                adapter, reference, request.authorization_id)
            try:
                observed = ProviderStatus.model_validate(adapter.track(
                    service_id=case["service_id"], reference=reference, timeout=min(timeout, 15)))
            except TrackingUnavailable:
                raise
            except Exception:
                raise TrackingUnavailable("The approved tracking provider is unavailable or returned an invalid observation. No case status was changed.") from None
            provider = adapter.provider_name
        else:
            simulated = [item for item in case["tracking"] if item["origin"] == "simulated"]
            if not simulated and not preparation_view(case, self.policy_loader(), self.corpus.snapshot())["review_valid"]:
                raise ValueError("Review the current preparation sheet before starting the local simulation")
            if simulated and simulated[-1]["status"] == "delivered":
                raise ValueError("This local simulation is complete")
            reference = simulated[0]["reference"] if simulated else "SIM-" + uuid4().hex[:12].upper()
            observed = self.simulated_tracking.track(len(simulated))
            provider = self.simulated_tracking.provider_name
        def change(stored):
            if request.mode == "approved_api" and isinstance(token, Account):
                self.tracking_authority.verify_completion(stored, token, adapter, reference, request.authorization_id)
            append_observation(stored, {"id": uuid4().hex, "origin": request.mode,
                "provider": provider, "reference": reference, **observed.model_dump(),
                "note": redact(observed.note), "recorded_at": utc_now()})
        return self.view(self.store.mutate(case_id, token, request.expected_revision, "tracking_observed", change, {"origin": request.mode}), token)

    @staticmethod
    def _check_reference(case, reference):
        existing = {item["reference"] for item in case["tracking"] if item["origin"] != "simulated"}
        if existing and reference not in existing:
            raise ValueError("This case already tracks a different official reference. Create another case for a different application.")

    @staticmethod
    def _apply_fact(case, request: FactUpdate, *, collection: str | None = None) -> None:
        pending = case.get("pending_fact")
        if pending and pending["field"] == request.field:
            case.pop("pending_fact")
        if request.value is None:
            case["facts"].pop(request.field, None)
        else:
            fact = {"value": request.value, "confirmed": request.confirmed, "origin": "user_statement", "updated_at": utc_now()}
            if collection:
                fact["collection"] = collection
            case["facts"][request.field] = fact
        if case["draft"]:
            case["draft"]["reviewed_revision"] = None

    def update_fact(self, case_id: str, token: CaseAccess, request: FactUpdate) -> dict:
        def change(case):
            self._apply_fact(case, request)
        return self.view(self.store.mutate(case_id, token, request.expected_revision, "fact_updated", change, {"field": request.field}), token)

    def _location_suggestion(self, conn, owner, case, field):
        destination = self.corpus.services[case["service_id"]]
        districts = REUSABLE_DISTRICTS.get(destination.state)
        if districts is None:
            return None
        suggestion = None
        for row in self.store.confirmed_fact_sources(conn, owner, case["id"], field):
            source = self.corpus.services.get(row["service_id"])
            if not source or source.state != destination.state:
                continue
            fact = json.loads(row["fact"])
            raw = fact.get("value")
            if not isinstance(raw, str) or not fact.get("updated_at"):
                return None
            if field == "district":
                value = district_name(search_text(raw))
                if value not in districts:
                    return None
            else:
                if search_text(raw) != search_text(destination.state):
                    return None
                value = destination.state
            if suggestion and suggestion["value"] != value:
                return None
            if suggestion is None:
                suggestion = {"id": digest([case["id"], row["id"], field, fact]), "field": field, "value": value,
                              "source_service_id": source.id, "source_service": source.title, "source_confirmed_at": fact["updated_at"]}
        return suggestion

    def reuse_fact(self, case_id: str, owner: Account, request: ReuseFact) -> dict:
        policy = self.policy_loader()
        details = {}
        with self.store.database.session() as conn:
            conn.execute("BEGIN IMMEDIATE")

            def apply(case):
                question = next_fact_question(case, policy) if not case.get("pending_fact") else None
                field = (question or {}).get("field")
                suggestion = self._location_suggestion(conn, owner, case, field) if field in {"resident_state", "district"} else None
                if not suggestion or suggestion["id"] != request.suggestion_id:
                    raise CaseConflict("The saved detail changed. Refresh the case before using it.")
                self._apply_fact(case, FactUpdate(expected_revision=request.expected_revision, field=field,
                                                 value=suggestion["value"], confirmed=True), collection="confirmed_reuse")
                details.update(field=field, source_service_id=suggestion["source_service_id"], source_confirmed_at=suggestion["source_confirmed_at"])
                case["facts"][field]["reused_from"] = {key: details[key] for key in ("source_service_id", "source_confirmed_at")}

            stored = self.store.mutate_in(conn, case_id, owner, request.expected_revision, "fact_reused", apply, details)
        return self.view(stored, owner)

    def propose_fact(self, case_id: str, token: CaseAccess, request: FactProposalRequest) -> dict:
        case = self.store.get(case_id, token)
        if case["revision"] != request.expected_revision:
            raise CaseConflict("This case changed. Refresh it before answering again.")
        if case.get("pending_fact"):
            raise CaseConflict("Confirm, correct or dismiss the saved suggestion first.")
        question = next_fact_question(case, self.policy_loader())
        if question is None or question["field"] != request.field:
            raise CaseConflict("The next question changed. Refresh the case before answering.")
        reply = request.reply.strip()
        if not reply:
            raise ValueError("Enter a reply to the question.")
        value = local_fact(request.field, reply)
        source = "local"
        if value is None and request.use_model:
            if reply != redact(reply):
                raise ValueError("Remove contact details and identification numbers before using model assistance.")
            if self.fact_extractor is None:
                raise ProviderUnavailable("Model assistance is unavailable. Enter a short reply or save the fact manually.")
            value = self.fact_extractor(request.field, reply)
            source = "model"
        if value is not None:
            try:
                value = FactUpdate(expected_revision=request.expected_revision, field=request.field, value=value, confirmed=False).value
            except ValidationError:
                value = None
        if value is None or (isinstance(value, str) and value != redact(value)):
            return {"case": self.get(case_id, token), "message": "I couldn’t identify a value for this question. Try a shorter reply or enter it under Your facts."}

        proposal = {"id": uuid4().hex, "field": request.field, "label": question["label"], "type": question["type"],
                    "value": value, "source": source, "created_at": utc_now()}

        def change(stored):
            stored["pending_fact"] = proposal

        stored = self.store.mutate(case_id, token, request.expected_revision, "fact_proposed", change,
                                   {"field": request.field, "source": source})
        return {"case": self.view(stored, token), "message": None}

    def decide_fact(self, case_id: str, token: CaseAccess, request: FactDecision) -> dict:
        case = self.store.get(case_id, token)
        pending = case.get("pending_fact")
        if case["revision"] != request.expected_revision or not pending or pending["id"] != request.proposal_id:
            raise CaseConflict("This suggestion is no longer current. Refresh the case before trying again.")

        def change(stored):
            if request.decision == "dismiss":
                stored.pop("pending_fact")
                return
            value = request.value if request.decision == "correct" else pending["value"]
            if isinstance(value, str) and value != redact(value):
                raise ValueError("Enter the requested fact without contact details or identification numbers.")
            try:
                update = FactUpdate(expected_revision=request.expected_revision, field=pending["field"], value=value, confirmed=True)
            except ValidationError:
                raise ValueError("Enter a valid value for the suggested fact.") from None
            collection = "conversation_corrected" if request.decision == "correct" else "conversation_confirmed"
            self._apply_fact(stored, update, collection=collection)

        kind = {"confirm": "fact_confirmed", "correct": "fact_corrected", "dismiss": "fact_proposal_dismissed"}[request.decision]
        stored = self.store.mutate(case_id, token, request.expected_revision, kind, change,
                                   {"field": pending["field"], "source": pending["source"]})
        return self.view(stored, token)

    def record_query(self, case_id: str, token: CaseAccess, message: str, result: dict) -> dict:
        def change(case):
            case["queries"] = (case["queries"] + [{"question": redact(message), "answer": result["answer"],
                "answer_explanation": result.get("answer_explanation"), "locale": result.get("locale", "en"),
                "status": result["status"], "created_at": utc_now(), "citations": result["citations"]}])[-12:]
            evidence = {item["id"]: item for item in case["evidence"]}
            for item in result["citations"]:
                if case["service_id"] in item["service_ids"]:
                    evidence[item["id"]] = {key: item[key] for key in ("id", "source_id", "url", "title", "text_sha256", "verified_at")}
            case["evidence"] = list(evidence.values())[-80:]
        return self.view(self.store.mutate(case_id, token, None, "query_attached", change), token)
