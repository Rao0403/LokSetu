from __future__ import annotations

import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.sqlite import LokSetuStore
from app.orchestrator.workflow import LokSetuWorkflow


def workflow() -> LokSetuWorkflow:
    db_path = Path(tempfile.gettempdir()) / f"loksetu-test-workflow-{uuid.uuid4().hex}.sqlite3"
    return LokSetuWorkflow(store=LokSetuStore(db_path))


class WorkflowTests(unittest.TestCase):
    def test_workflow_discovers_and_evaluates_service(self) -> None:
        result = workflow().run(
            message="I need an income certificate in Maharashtra",
            profile={
                "full_name": "Aryan Rao",
                "state": "Maharashtra",
                "district": "Pune",
                "annual_income": 240000,
            },
            session_id="test-session",
        )
        self.assertEqual(result["selected_service"]["id"], "mh-income-certificate")
        self.assertEqual(result["runtime_mode"], "deterministic")
        self.assertEqual(result["eligibility"]["status"], "eligible")
        self.assertTrue(result["citations"])
        self.assertGreaterEqual(len(result["audit_events"]), 2)

    def test_workflow_submits_and_tracks_simulated_application(self) -> None:
        engine = workflow()
        submitted = engine.run(
            message="Submit application for Maharashtra income certificate",
            selected_service_id="mh-income-certificate",
            profile={
                "full_name": "Aryan Rao",
                "state": "Maharashtra",
                "district": "Pune",
                "annual_income": 240000,
            },
            form={
                "full_name": "Aryan Rao",
                "district": "Pune",
                "annual_income": 240000,
            },
            submit=True,
            session_id="submit-session",
        )
        self.assertTrue(submitted["application"]["accepted"])
        application_id = submitted["application"]["application_id"]

        tracked = engine.run(
            message=f"Track application {application_id}",
            application_id=application_id,
            session_id="submit-session",
        )
        self.assertEqual(tracked["tracking"]["application_id"], application_id)
        self.assertEqual(tracked["tracking"]["status"], "submitted")


if __name__ == "__main__":
    unittest.main()
