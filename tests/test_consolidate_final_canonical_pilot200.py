"""Focused safety checks for the Fixed Pilot 200 consolidation boundary."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

from scripts import consolidate_final_canonical_pilot200 as freeze


class FinalCanonicalConsolidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review, _ = freeze.load_review_rows()
        cls.pilot = freeze.read_csv(freeze.PILOT)
        cls.raw = freeze.read_csv(freeze.ORIGINAL_TEST)
        cls.manifest = json.loads(freeze.MANIFEST.read_text(encoding="utf-8"))

    def test_recorded_hash_and_frozen_lineage(self):
        self.assertEqual(freeze.verify_workbook_hash(), freeze.sha256(freeze.WORKBOOK))
        freeze.validate_lineage(self.review, self.pilot, self.raw, self.manifest)
        self.assertEqual(len(self.review), 200)

    def test_rejects_raw_or_source_id_mutation(self):
        changed = [dict(row) for row in self.review]
        changed[0]["raw_text"] = "unapproved replacement"
        with self.assertRaisesRegex(ValueError, "Raw differs"):
            freeze.validate_lineage(changed, self.pilot, self.raw, self.manifest)
        changed = [dict(row) for row in self.review]
        changed[0]["source_id"] = changed[1]["source_id"]
        with self.assertRaisesRegex(ValueError, "unique source IDs"):
            freeze.validate_lineage(changed, self.pilot, self.raw, self.manifest)

    def test_hash_mismatch_stops_and_numeric_cell_requires_raw_match(self):
        with tempfile.TemporaryDirectory() as directory:
            record = Path(directory) / "sha256.txt"
            record.write_text("0" * 64, encoding="utf-8")
            with patch.object(freeze, "HASH_RECORD", record):
                with self.assertRaisesRegex(ValueError, "mismatch"):
                    freeze.verify_workbook_hash()
        workbook = Workbook()
        cell = workbook.active["A1"]
        cell.value = 2009
        self.assertEqual(freeze.cell_text(cell, source_id="test_001583", field="final_canonical", raw_text="2009"), ("2009", True))
        with self.assertRaisesRegex(ValueError, "unsupported"):
            freeze.cell_text(cell, source_id="test_001583", field="final_canonical", raw_text="2008")

    def test_versioned_export_round_trip_when_present(self):
        if not freeze.FINAL_CSV.exists():
            self.skipTest("Versioned export has not been generated yet")
        final = freeze.read_csv(freeze.FINAL_CSV)
        audit = freeze.read_csv(freeze.AUDIT_CSV)
        self.assertEqual(len(final), 200)
        self.assertEqual(len(audit), 200)
        self.assertEqual([row["source_id"] for row in final], self.manifest["selected_source_ids"])
        self.assertTrue(all(row["review_status"] == "HUMAN_APPROVED" for row in final))
        for record, original in zip(final, self.review):
            self.assertEqual(record["final_canonical"], original["final_canonical"])
        self.assertTrue(freeze.FINAL_CSV.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertTrue(freeze.AUDIT_CSV.read_bytes().startswith(b"\xef\xbb\xbf"))


if __name__ == "__main__":
    unittest.main()
