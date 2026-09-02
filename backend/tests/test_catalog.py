from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.catalog import Catalog


class CatalogTests(unittest.TestCase):
    def test_catalog_loads_v1_records(self) -> None:
        catalog = Catalog()
        self.assertGreaterEqual(len(catalog.records), 20)
        self.assertIsNotNone(catalog.get("mh-income-certificate"))
        self.assertIsNotNone(catalog.get("ka-gruha-lakshmi"))

    def test_catalog_search_prefers_state_certificate(self) -> None:
        catalog = Catalog()
        results = catalog.search("Maharashtra income certificate", limit=3)
        self.assertEqual(results[0][0].id, "mh-income-certificate")

    def test_catalog_search_supports_multilingual_aliases(self) -> None:
        catalog = Catalog()
        results = catalog.search("ಕರ್ನಾಟಕ ಆದಾಯ ಪ್ರಮಾಣಪತ್ರ ಬೇಕು", limit=5)
        self.assertIn("ka-income-certificate", [record.id for record, _score in results])


if __name__ == "__main__":
    unittest.main()
