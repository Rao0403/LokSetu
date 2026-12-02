from __future__ import annotations

from app.cases.capabilities import service_capabilities
from app.cases.fact_assistance import next_fact_question
from app.cases.impact import assess_impact, capture_policy
from app.cases.policy import assess_eligibility
from app.cases.preparation import preparation_view
from app.cases.readiness import assess_readiness
from app.cases.store import CaseConflict, CaseNotFound
from app.core.accounts import Account
from app.goals.planning import CASE_WORK, compose
from app.goals.live_discovery import official_candidates
from app.integrations.department_contract import DEPARTMENTS, SANDBOX_DEPENDENCIES
from app.query.discovery import discover_services
from app.query.official import public_question, resolve_official
from app.query.workflow import redact


class GoalService:
    def __init__(self, store, cases, *, planner_gateway=None, official_search=None, sandbox=None, vault=None):
        self.store, self.cases = store, cases
        self.planner_gateway, self.official_search = planner_gateway, official_search
        self.sandbox, self.vault = sandbox, vault

    def capabilities(self):
        policy, evidence = self.cases.policy_loader(), self.cases.corpus.snapshot()
        registry = {scope.id: service_capabilities(scope, policy, evidence) for scope in self.cases.corpus.services.values()}
        if self.sandbox:
            for service_id, department in DEPARTMENTS.items():
                if service_id in registry:
                    registry[service_id]["simulated_submission"] = True
                    registry[service_id]["tracking"].append("simulated_department")
                    registry[service_id]["sandbox_department"] = department
                    registry[service_id]["document_reuse"] = self.sandbox.vault is not None
                    registry[service_id]["sandbox_prerequisite"] = SANDBOX_DEPENDENCIES.get(service_id)
        return registry

    def create(self, owner, request):
        description = redact(request.description.strip())
        if not description:
            raise ValueError("Describe what you want to achieve.")
        candidates = self._catalog_candidates(description)
        notice = None
        if request.search_official:
            if self.official_search:
                live, notice, _ = self._live_candidates(request.description.strip(), candidates, request.locale)
                candidates.extend(live)
            else:
                notice = "Live official search is unavailable. Reviewed options are still available."
        if not candidates:
            candidates = [{"id": "unverified", "title": "Find applicable official guidance", "source": "unverified",
                           "urls": [], "capabilities": {}}]
        gateway = self.planner_gateway if request.search_official and public_question(request.description) else None
        tasks, mode = compose(description, candidates, gateway)
        goal = self.store.create(owner, description, candidates, tasks, mode, notice)
        return self.refresh(owner, goal["id"])

    def _catalog_candidates(self, question):
        capabilities = self.capabilities()
        return [{"id": item["id"], "title": item["title"], "source": "reviewed_catalog", "urls": item["portal_urls"],
                 "reason": item["reason"], "state": item["state"], "evidence": item["evidence"],
                 "match_status": "preliminary_catalog_match",
                 "capabilities": capabilities[item["id"]]}
                for item in discover_services(question, self.cases.corpus)["candidates"]]

    def _live_candidates(self, question, existing, locale):
        result = resolve_official(question, None, self.official_search, timeout=22, locale=locale, discover=True)
        if result["status"] != "answered":
            return [], result["answer"], result["status"]
        return official_candidates(result, existing), None, result["status"]

    def research(self, owner, goal_id, request):
        before = self.refresh(owner, goal_id)
        if before["state"] != "active" or before["revision"] != request.expected_revision:
            raise CaseConflict("Resume or refresh the goal before looking for new options.")
        if not request.question.strip() or not public_question(request.question):
            raise ValueError("Use a public question without personal identifiers or links.")
        existing = [candidate for candidate in before["candidates"] if candidate["id"] != "unverified"]
        known_ids = {candidate["id"] for candidate in existing}
        additions = [candidate for candidate in self._catalog_candidates(request.question) if candidate["id"] not in known_ids]
        notice = None
        if self.official_search and len(existing) + len(additions) < 6:
            live, notice, _ = self._live_candidates(request.question, existing + additions, request.locale)
            additions.extend(live)
        additions = additions[:max(0, 6 - len(existing))]

        def append(conn, goal):
            goal["discovery_notice"] = notice or (None if additions else "No new official options were found for this question.")
            if additions:
                goal["candidates"] = existing + additions
                goal["tasks"] = [task for task in goal["tasks"] if task["candidate"] != "unverified"]
                tasks, _ = compose(request.question, additions)
                prefix = f"r{goal['revision']}-"
                for task in tasks:
                    task["key"] = prefix + task["key"]
                    task["depends_on"] = [prefix + key for key in task["depends_on"]]
                goal["tasks"].extend(tasks)
                self._advance(conn, owner, goal)

        return self.store.mutate(owner, goal_id, append, revision=request.expected_revision, event="options_updated")

    def refresh(self, owner, goal_id, *, reviewed=None):
        goal = self.store.refresh(owner, goal_id, lambda conn, goal: self._advance(conn, owner, goal, reviewed))
        if self.sandbox and self.sandbox.vault and goal["state"] == "active" and goal.get("sandbox_dependencies"):
            for task in goal["tasks"]:
                event = task.get("observation")
                if event and event.get("department") == "revenue" and event["status"] == "approved" and event.get("certificate"):
                    self.sandbox.vault.keep_certificate(owner, event, automatic=True)
                if task["kind"] == "sandbox_preparation" and task["status"] == "sandbox_review_needed":
                    prerequisite = goal["sandbox_dependencies"].get(task["candidate"])
                    issued = next((item["observation"].get("certificate") for item in goal["tasks"]
                                   if item["kind"] == "sandbox_tracking" and item["candidate"] == prerequisite
                                   and (item.get("observation") or {}).get("status") == "approved"), None)
                    self.sandbox.prepare_ready(owner, task["case_id"], certificate=issued)
        return goal

    def reusable_revenue(self, owner, *, conn=None):
        if not self.sandbox or not self.sandbox.vault:
            return None
        if conn is None:
            with self.store.database.session() as connection:
                return self.reusable_revenue(owner, conn=connection)
        rows = conn.execute("""SELECT DISTINCT s.case_id FROM sandbox_observations s JOIN citizen_cases c ON c.id=s.case_id
            WHERE c.owner_id=? AND json_extract(s.payload, '$.department')='revenue'
            AND json_extract(s.payload, '$.status')='approved' ORDER BY s.seq DESC""", (owner.id,))
        for row in rows:
            event = self.sandbox.latest(conn, row["case_id"])
            if not event or event["status"] != "approved":
                continue
            recorded = conn.execute("""SELECT 1 FROM vault_documents WHERE owner_id=? AND kind='issued'
                AND provenance='simulated_provider' AND json_extract(confirmed, '$.reference')=?""",
                (owner.id, event["certificate"])).fetchone()
            if recorded:
                return {"case_id": row["case_id"], "reference": event["certificate"]}
        return None

    def enable_sandbox(self, owner, goal_id, revision):
        if not self.sandbox or not self.sandbox.vault:
            raise CaseConflict("The document-backed sandbox is unavailable.")
        def apply(conn, goal):
            if goal["state"] != "active":
                raise CaseConflict("Resume the goal before adding a simulated journey.")
            self.add_sandbox(goal, self.capabilities())
            self._advance(conn, owner, goal)

        return self.store.mutate(owner, goal_id, apply, revision=revision, event="sandbox_journey_enabled")

    def add_sandbox(self, goal, registry):
        if not self.sandbox or not self.sandbox.vault:
            raise CaseConflict("The document-backed sandbox is unavailable.")
        candidates = {item["id"]: item for item in goal["candidates"]}
        rules = {service: dependency for service, dependency in SANDBOX_DEPENDENCIES.items() if service in candidates}
        if not rules:
            raise CaseConflict("There is no cross-department sandbox route for this goal.")
        for dependency in sorted(set(rules.values()) - candidates.keys()):
            scope = self.cases.corpus.services[dependency]
            candidate = {"id": dependency, "title": scope.title, "source": "reviewed_catalog",
                         "urls": scope.handoff_urls, "capabilities": registry[dependency]}
            goal["candidates"].append(candidate)
            tasks, _ = compose(goal["description"], [candidate])
            prefix = f"prerequisite-{dependency}-"
            for task in tasks:
                task["key"] = prefix + task["key"]
                task["depends_on"] = [prefix + key for key in task["depends_on"]]
            goal["tasks"].extend(tasks)
        goal["sandbox_dependencies"] = rules

    def refresh_active(self, after=0):
        rows = self.store.active(after)
        if not rows:
            return 0
        reviewed = (self.cases.policy_loader(), self.cases.corpus.snapshot())
        for row in rows:
            try:
                self.refresh(Account(row["owner_id"], "", "citizen"), row["id"], reviewed=reviewed)
            except CaseNotFound:
                continue
        return rows[-1]["rowid"] if len(rows) == 50 else 0

    def control(self, owner, goal_id, request):
        def apply(conn, goal):
            transitions = {("active", "pause"): "paused", ("paused", "resume"): "active",
                           ("active", "cancel"): "cancelled", ("paused", "cancel"): "cancelled"}
            state = transitions.get((goal["state"], request.action))
            if state is None:
                raise CaseConflict("This goal cannot make that transition.")
            goal["state"] = state
            self._advance(conn, owner, goal)

        return self.store.mutate(owner, goal_id, apply, revision=request.expected_revision, event=f"goal_{request.action}")

    def finish_task(self, owner, goal_id, task_key, revision):
        def apply(conn, goal):
            self._advance(conn, owner, goal)
            task = next((item for item in goal["tasks"] if item["key"] == task_key), None)
            if task is None:
                raise CaseNotFound("Task not found")
            if goal["state"] != "active" or task["status"] != "waiting_for_you" or task["kind"] not in {"open_case", "handoff"}:
                raise CaseConflict("This task is not ready for confirmation.")
            if task["kind"] == "open_case":
                self.open_approved_case(conn, owner, goal, task)
            task["status"] = "handed_off" if task["kind"] == "handoff" else "completed"
            self._advance(conn, owner, goal)

        return self.store.mutate(owner, goal_id, apply, revision=revision, event=f"confirmed:{task_key}")

    def open_approved_case(self, conn, owner, goal, task):
        scope = self.cases.corpus.services.get(task["candidate"])
        if scope is None:
            raise CaseConflict("This service is no longer available for a guided case.")
        baseline = capture_policy({"service_id": scope.id}, self.cases.policy_loader(), self.cases.corpus.snapshot())
        case, _ = self.cases.store.create_in(conn, scope.id, goal["description"], baseline, owner)
        task.update(case_id=case["id"], status="completed")

    def _advance(self, conn, owner, goal, reviewed=None):
        if goal["state"] != "active":
            return
        tasks = {task["key"]: task for task in goal["tasks"]}
        simulated_tasks = {task["candidate"]: task for task in tasks.values() if task["kind"] == "sandbox_tracking"}
        cases = {}
        policy, evidence = reviewed or (None, None)
        work = {}
        for task in goal["tasks"]:
            if task["kind"] in {"sandbox_tracking", "sandbox_preparation"}:
                continue
            if task["status"] == "handed_off":
                continue
            if task["kind"] == "open_case" and task["case_id"]:
                try:
                    case = self.cases.store._read(conn, task["case_id"], owner)
                    cases[task["candidate"]] = case
                    if policy is None:
                        policy, evidence = self.cases.policy_loader(), self.cases.corpus.snapshot()
                    material = self.vault.case_material(owner, case["id"], conn=conn, case=case) if self.vault else {}
                    work[task["candidate"]] = self.case_work(case, policy, evidence, material)
                    continue
                except CaseNotFound:
                    task["case_id"] = None
            if task["kind"] == "review_packet":
                linked_case = cases.get(task["candidate"])
                task["case_id"] = linked_case["id"] if linked_case else None
            if any(tasks[key]["status"] not in {"completed", "handed_off"} for key in task["depends_on"]):
                task["status"] = "waiting_for_dependency"
            elif task["kind"] == "review_packet":
                case = cases[task["candidate"]]
                if policy is None:
                    policy, evidence = self.cases.policy_loader(), self.cases.corpus.snapshot()
                task["status"] = "completed" if preparation_view(case, policy, evidence)["review_valid"] else "waiting_for_case"
            elif task["kind"] == "verify":
                task["status"] = "blocked"
            elif task["kind"] in CASE_WORK:
                case = cases[task["candidate"]]
                task.update(case_id=case["id"], status=work[task["candidate"]].get(task["kind"], "completed"))
            else:
                task["status"] = "waiting_for_you"
        existing = {(task["candidate"], task["kind"]): task for task in goal["tasks"]}
        for candidate, steps in work.items():
            opening = existing[candidate, "open_case"]
            for kind, status in steps.items():
                if (candidate, kind) not in existing and status != "completed":
                    goal["tasks"].append({"key": kind + ":" + candidate, "candidate": candidate, "kind": kind,
                                          "title": opening["title"], "case_id": opening["case_id"],
                                          "depends_on": [opening["key"]], "status": status})
        if self.sandbox:
            if self.sandbox.vault:
                goal["sandbox_available"] = any(candidate["id"] in SANDBOX_DEPENDENCIES for candidate in goal["candidates"])
            for candidate, tracking in simulated_tasks.items():
                if candidate not in cases and tracking["case_id"]:
                    tracking.update(case_id=None, status="sandbox_case_removed", observation=None)
            for candidate, case in cases.items():
                if candidate in DEPARTMENTS:
                    self._observe_sandbox(conn, goal, candidate, case["id"], simulated_tasks.get(candidate))
            if self.sandbox.vault:
                self._plan_sandbox(conn, owner, goal, cases)

    @staticmethod
    def case_work(case, policy, evidence, material):
        readiness = assess_readiness(case, policy, evidence)
        prep = preparation_view(case, policy, evidence)
        eligibility = assess_eligibility(case, policy, evidence)
        question = next_fact_question(case, policy)
        impact = assess_impact(case, policy, evidence)
        result = {
            "clarify_information": "waiting_for_information" if question or case.get("pending_fact") else "completed",
            "research_requirement": "needs_official_verification" if impact["changes"] or impact["unresolved_bases"]
              or any("not established" in item for item in readiness["blockers"])
              or any(item["status"] == "needs_evidence_review" for item in readiness["requirements"]) else "completed",
            "confirm_documents": "waiting_for_document_review" if any(item["status"] == "missing" for item in readiness["requirements"]) else "completed",
            "check_requirements": "waiting_for_information" if any(item["status"] == "condition_unknown" for item in readiness["requirements"]) else "completed",
            "prepare_application": "waiting_for_preparation" if prep["missing_fields"] else "completed",
        }
        if eligibility["checks"]:
            result["check_eligibility"] = "waiting_for_information" if eligibility["missing_fields"] else (
                "needs_official_verification" if eligibility["comparison_status"] == "official_verification_required" else "completed")
        if readiness["dependencies"]:
            result["verify_prerequisite"] = "waiting_for_document_review" if all(item["status"] == "reported_available" for item in readiness["dependencies"]) else "needs_official_verification"
        if material.get("conflicts"):
            result["confirm_documents"] = "document_conflict"
        return result

    def _plan_sandbox(self, conn, owner, goal, cases):
        workflow = goal.get("sandbox_dependencies", {})
        for service in sorted(set(workflow) | set(workflow.values())):
            prerequisite = workflow.get(service)
            case = cases.get(service)
            preceding_case = cases.get(prerequisite)
            event = self.sandbox.latest(conn, case["id"]) if case else None
            previous = self.sandbox.latest(conn, preceding_case["id"]) if preceding_case else None
            shared = self.sandbox.vault.shared(conn, case["id"], owner.id) if case else []
            required = {"enrolment", "issued"} if prerequisite else {"replacement" if event else "original"}
            opening = next(item for item in goal["tasks"] if item["candidate"] == service and item["kind"] == "open_case")
            key = "sandbox-prepare:" + service
            task = next((item for item in goal["tasks"] if item["key"] == key), None)
            if task is None:
                dependencies = [opening["key"]]
                if prerequisite:
                    dependencies.append("sandbox:" + prerequisite)
                task = {"key": key, "kind": "sandbox_preparation", "candidate": service, "title": opening["title"], "depends_on": dependencies}
                goal["tasks"].append(task)
            if event and event["status"] in {"submitted", "approved", "rejected"}:
                status = "completed"
            elif not case or (prerequisite and (not previous or previous["status"] != "approved")):
                status = "waiting_for_dependency"
            elif self.sandbox.pending(conn, case["id"]):
                status = "awaiting_receipt"
            elif event and event.get("reason") != "replace_income_proof":
                status = "needs_official_verification"
            else:
                available = {item["kind"] for item in shared}
                if prerequisite:
                    available = {item["kind"] for item in shared if item["kind"] != "issued" or item["reference"] == previous["certificate"]}
                status = "sandbox_review_needed" if required <= available else "replacement_needed" if event else "sandbox_documents_needed"
            suggestions = []
            if status in {"replacement_needed", "sandbox_documents_needed"}:
                suggestions = self.sandbox.vault.suggested_proofs(conn, owner.id, required - available,
                                                               previous.get("certificate") if previous else None)
            task.update(status=status, case_id=case["id"] if case else None, suggested_documents=suggestions)
            tracking_key = "sandbox:" + service
            tracking = next((item for item in goal["tasks"] if item["key"] == tracking_key), None)
            if tracking is None:
                tracking = {"key": tracking_key, "kind": "sandbox_tracking", "candidate": service, "title": opening["title"],
                            "status": "waiting_for_dependency", "case_id": None, "observation": None}
                goal["tasks"].append(tracking)
            tracking["depends_on"] = [key]

    def _observe_sandbox(self, conn, goal, candidate, case_id, task):
        event = self.sandbox.latest(conn, case_id)
        pending = self.sandbox.pending(conn, case_id)
        if event is None and not pending:
            if task and task["status"] == "awaiting_receipt":
                task.update(status="sandbox_review_needed", observation=None)
            return
        if task is None:
            opening = next(item for item in goal["tasks"] if item["candidate"] == candidate and item["kind"] == "open_case")
            task = {"key": "sandbox:" + candidate, "kind": "sandbox_tracking", "candidate": candidate,
                    "title": opening["title"], "depends_on": [opening["key"]]}
            goal["tasks"].append(task)
        status = {"submitted": "waiting_for_department", "correction_requested": "correction_required",
                  "approved": "completed", "rejected": "sandbox_rejected"}
        state = "awaiting_receipt" if pending else status.get(event["status"], "needs_official_verification")
        task.update(case_id=case_id, status=state, observation=event)
