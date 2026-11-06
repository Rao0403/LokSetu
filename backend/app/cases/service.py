from __future__ import annotations

from app.cases.models import CreateCase, FactUpdate
from app.cases.store import CaseStore
from app.db.sqlite import utc_now
from app.query.workflow import redact
from app.retrieval.evidence import EvidenceCorpus


class CaseService:
    def __init__(self, store: CaseStore, corpus: EvidenceCorpus):
        self.store, self.corpus = store, corpus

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
        evidence = [{**item, "current": item["id"] in current and current[item["id"]].text_sha256 == item["text_sha256"]}
                    for item in case["evidence"]]
        return {**case, "evidence": evidence, "service_title": service.title,
                "limitations": service.limitations, "handoff_urls": service.handoff_urls,
                "next_actions": ["Confirm relevant facts in this case.", "Ask a service question to attach current official evidence."]}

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
