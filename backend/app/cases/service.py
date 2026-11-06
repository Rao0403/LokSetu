from __future__ import annotations

from app.cases.models import CreateCase, DocumentUpdate, DraftUpdate, FactUpdate
from app.cases.preparation import preparation_view, validate_changes
from app.cases.store import CaseConflict
from app.cases.readiness import DOCUMENTS, assess_readiness
from app.cases.store import CaseStore
from app.cases.policy import assess_eligibility, load_policy
from app.db.sqlite import utc_now
from app.query.workflow import redact
from app.retrieval.evidence import EvidenceCorpus


class CaseService:
    def __init__(self, store: CaseStore, corpus: EvidenceCorpus, policy_loader=load_policy):
        self.store, self.corpus = store, corpus
        self.policy_loader = policy_loader

    def create(self, request: CreateCase) -> dict:
        if request.service_id not in self.corpus.services:
            raise ValueError("Choose a supported service")
        if not request.goal.strip():
            raise ValueError("Enter the purpose of this case")
        case, token = self.store.create(request.service_id, redact(request.goal.strip()))
        return {"case": self.view(case), "access_token": token}

    def get(self, case_id: str, token: str) -> dict:
        result = self.view(self.store.get(case_id, token))
        result["events"] = self.store.events(case_id, token)
        return result

    def view(self, case: dict) -> dict:
        service = self.corpus.services[case["service_id"]]
        current = self.corpus.snapshot()
        policy = self.policy_loader()
        eligibility = assess_eligibility(case, policy, current)
        readiness = assess_readiness(case, policy, current)
        preparation = preparation_view(case, policy, current)
        evidence = [{**item, "current": item["id"] in current and current[item["id"]].text_sha256 == item["text_sha256"]}
                    for item in case["evidence"]]
        actions = ["Confirm: " + item["label"] for item in eligibility["checks"] if item["actual"] is None]
        if any(item["evidence"] is None for item in eligibility["checks"]):
            actions.append("Current evidence needs review before the affected conditions can be assessed.")
        if eligibility["status"] == "conditions_not_met":
            actions.append("Review the unmet published conditions; correct any inaccurate statements.")
        actions.extend(readiness["blockers"])
        if preparation["missing_fields"]:
            actions.append("Complete the missing preparation-sheet fields: " + ", ".join(preparation["missing_fields"]))
        elif not preparation["review_valid"]:
            actions.append("Review the current preparation sheet and unresolved official requirements.")
        return {**case, "evidence": evidence, "service_title": service.title, "eligibility": eligibility, "readiness": readiness, "preparation": preparation,
                "limitations": service.limitations, "handoff_urls": service.handoff_urls,
                "next_actions": actions or ["Review the service requirements and prepare your next step."]}

    def save_assessment(self, case_id: str, token: str, revision: int) -> dict:
        def change(case):
            assessment = assess_eligibility(case, self.policy_loader(), self.corpus.snapshot())
            case["assessments"] = (case["assessments"] + [{**assessment, "created_at": utc_now(), "case_revision": case["revision"]}])[-20:]
        return self.view(self.store.mutate(case_id, token, revision, "eligibility_assessed", change))

    def update_document(self, case_id: str, token: str, request: DocumentUpdate) -> dict:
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
        return self.view(self.store.mutate(case_id, token, request.expected_revision, "document_reported", change, {"document_type": request.document_type}))

    def create_prerequisite(self, case_id: str, token: str, revision: int) -> dict:
        case = self.store.get(case_id, token)
        readiness = assess_readiness(case, self.policy_loader(), self.corpus.snapshot())
        if not any(item["evidence"] for item in readiness["dependencies"]):
            raise ValueError("Current reviewed evidence is required to establish this preparation relationship")
        parent, child, child_token = self.store.create_income_prerequisite(case_id, token, revision)
        return {"case": self.view(parent), "prerequisite": {"case": self.view(child), "access_token": child_token}}

    def save_draft(self, case_id: str, token: str, request: DraftUpdate) -> dict:
        def change(case):
            validate_changes(case["service_id"], request.fields)
            previous = case["draft"] or {"fields": {}, "version": 0, "history": []}
            history = previous.get("history", [])
            if previous["version"]:
                history = (history + [{"version": previous["version"], "fields": previous["fields"], "updated_at": previous["updated_at"]}])[-20:]
            fields = {**previous["fields"], **{key: value.strip() for key, value in request.fields.items()}}
            case["draft"] = {"fields": fields, "version": previous["version"] + 1, "history": history,
                "updated_at": utc_now(), "status": "editing", "reviewed_revision": None, "review_sha256": None}
        return self.view(self.store.mutate(case_id, token, request.expected_revision, "draft_saved", change, {"fields": sorted(request.fields)}))

    def review_draft(self, case_id: str, token: str, revision: int) -> dict:
        def change(case):
            preparation = preparation_view(case, self.policy_loader(), self.corpus.snapshot())
            if not case["draft"] or preparation["missing_fields"]:
                raise ValueError("Complete the preparation fields before reviewing the sheet")
            case["draft"].update({"reviewed_revision": case["revision"] + 1, "review_sha256": preparation["input_sha256"],
                                  "status": "reviewed", "reviewed_at": utc_now()})
        return self.view(self.store.mutate(case_id, token, revision, "draft_reviewed", change))

    def pause_draft(self, case_id: str, token: str, revision: int, resume=False) -> dict:
        def change(case):
            if not case["draft"]:
                raise ValueError("Save a preparation sheet first")
            case["draft"]["status"] = "editing" if resume else "paused"
        return self.view(self.store.mutate(case_id, token, revision, "draft_resumed" if resume else "draft_paused", change))

    def preparation_packet(self, case_id: str, token: str) -> dict:
        case = self.get(case_id, token)
        if not case["preparation"]["review_valid"]:
            raise CaseConflict("Review the current preparation sheet before downloading it. Facts, documents or policy may have changed.")
        return {"kind": "citizen_reviewed_preparation_only", "case_id": case_id, "case_revision": case["revision"],
                "service": case["service_title"], "prepared_at": utc_now(), "fields": case["preparation"]["values"],
                "user_statements": case["facts"], "reported_documents": case["documents"],
                "eligibility": case["eligibility"], "readiness": case["readiness"],
                "official_portals": case["handoff_urls"], "limitations": case["limitations"] + [case["preparation"]["scope"]],
                "submitted_to_government": False}

    def update_fact(self, case_id: str, token: str, request: FactUpdate) -> dict:
        def change(case):
            if request.value is None:
                case["facts"].pop(request.field, None)
            else:
                case["facts"][request.field] = {"value": request.value, "confirmed": request.confirmed,
                                                "origin": "user_statement", "updated_at": utc_now()}
            if case["draft"]:
                case["draft"]["reviewed_revision"] = None
        return self.view(self.store.mutate(case_id, token, request.expected_revision, "fact_updated", change, {"field": request.field}))

    def record_query(self, case_id: str, token: str, message: str, result: dict) -> dict:
        def change(case):
            case["queries"] = (case["queries"] + [{"question": redact(message), "answer": result["answer"],
                "status": result["status"], "created_at": utc_now(), "citations": result["citations"]}])[-12:]
            evidence = {item["id"]: item for item in case["evidence"]}
            for item in result["citations"]:
                if case["service_id"] in item["service_ids"]:
                    evidence[item["id"]] = {key: item[key] for key in ("id", "source_id", "url", "title", "text_sha256", "verified_at")}
            case["evidence"] = list(evidence.values())[-80:]
        return self.view(self.store.mutate(case_id, token, None, "query_attached", change))
