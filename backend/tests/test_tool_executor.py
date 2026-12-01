import sys
import unittest
from pathlib import Path
from time import monotonic
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.tool_executor import Tool, ToolExecutor, ToolRejected
from app.query.models import StrictModel


class Arguments(StrictModel):
    revision: int


class ToolExecutorTests(unittest.TestCase):
    def test_schema_and_capabilities_are_checked_before_any_handler_runs(self):
        handler = Mock(return_value={"status": "ok"})
        executor = ToolExecutor({"inspect": Tool(Arguments, handler), "change": Tool(Arguments, handler, "case_write")},
                                deadline=monotonic() + 10, max_calls=4)
        for name, args, code in (
            ("private-name@example.com", "{}", "tool_not_allowed"),
            ("inspect", '{"revision":"12"}', "invalid_arguments"),
            ("inspect", '{"revision":12,"token":"private-token"}', "invalid_arguments"),
            ("change", '{"revision":12}', "confirmation_required"),
        ):
            with self.subTest(code=code), self.assertRaises(ToolRejected) as rejected:
                executor.execute(name, args)
            self.assertEqual(rejected.exception.code, code)
        handler.assert_not_called()
        self.assertIsNone(executor.events[0].tool)
        self.assertNotIn("private-", repr(executor.events))
        self.assertEqual(executor.calls, 4)

    def test_dispatch_uses_the_original_deadline_and_does_not_retry(self):
        handler = Mock(return_value={"status": "ok"})
        tools = {"inspect": Tool(Arguments, handler)}
        executor = ToolExecutor(tools, deadline=monotonic() + 10, max_calls=1)
        self.assertEqual(executor.execute("inspect", {"revision": 2}, timeout=1), {"status": "ok"})
        self.assertEqual(handler.call_args.args[0].revision, 2)
        self.assertGreater(handler.call_args.args[1], 0)
        self.assertLessEqual(handler.call_args.args[1], 1)
        with self.assertRaises(ToolRejected) as exhausted:
            executor.execute("inspect", {"revision": 2})
        self.assertEqual(exhausted.exception.code, "budget_exhausted")
        expired = ToolExecutor(tools, deadline=monotonic() - 1, max_calls=1)
        with self.assertRaises(ToolRejected) as exhausted:
            expired.execute("inspect", {"revision": 2}, timeout=60)
        self.assertEqual(exhausted.exception.code, "budget_exhausted")
        handler.assert_called_once()
