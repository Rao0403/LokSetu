from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.orchestrator.runtime import get_runtime_mode


class RuntimeModeTests(unittest.TestCase):
    def test_defaults_to_deterministic(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(get_runtime_mode(), "deterministic")

    def test_accepts_explicit_deterministic_mode(self) -> None:
        self.assertEqual(get_runtime_mode(" DETERMINISTIC "), "deterministic")

    def test_rejects_unimplemented_mode(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unsupported LokSetu runtime mode"):
            get_runtime_mode("multi_agent")


if __name__ == "__main__":
    unittest.main()
