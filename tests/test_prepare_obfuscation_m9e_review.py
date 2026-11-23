"""Integrity checks for the M9E human-review template."""

import sys
import unittest
import zipfile
from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from prepare_obfuscation_m9e_review_data import prepare  # noqa: E402


WORKBOOK = ROOT / "data/interim/obfuscation_v2_m9e/m9e_contextual_review_template.xlsx"


class M9EWorkbookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepared = prepare()
        cls.workbook = load_workbook(WORKBOOK, data_only=True)

    @classmethod
    def tearDownClass(cls):
        cls.workbook.close()

    def test_complete_row_by_row_round_trip(self):
        self.assertEqual(self.workbook.sheetnames, [s["name"] for s in self.prepared["sheets"]])
        for block in self.prepared["sheets"]:
            sheet = self.workbook[block["name"]]
            self.assertEqual(sheet.max_row, len(block["rows"]) + 1)
            self.assertEqual(sheet.max_column, len(block["headers"]))
            expected_rows = [tuple(block["headers"])] + [
                tuple(None if value == "" else value for value in row)
                for row in block["rows"]
            ]
            self.assertEqual(list(sheet.values), expected_rows)
            self.assertEqual(sheet.freeze_panes, "A2")

    def test_review_fields_blank_and_dropdowns_present(self):
        expected = {
            "Lexical Variant Review": (124, [13, 14, 15, 16], "N2:N125"),
            "Contextual Occurrence Review": (330, [16, 17, 18, 19], "Q2:Q331"),
            "Historical Reuse": (8, [11, 12, 13, 14], "L2:L9"),
        }
        for name, (count, columns, validation_range) in expected.items():
            sheet = self.workbook[name]
            self.assertEqual(sheet.max_row - 1, count)
            self.assertTrue(sheet.tables)
            for row in sheet.iter_rows(min_row=2, values_only=True):
                self.assertTrue(all(row[index] is None for index in columns))
            self.assertEqual(str(sheet.data_validations.dataValidation[0].sqref), validation_range)

    def test_lineage_and_source_overview(self):
        lexical = self.workbook["Lexical Variant Review"]
        context = self.workbook["Contextual Occurrence Review"]
        overview = self.workbook["Source Overview"]
        lexical_ids = {row[0] for row in list(lexical.values)[1:]}
        rows = list(context.values)
        self.assertEqual(len(lexical_ids), 124)
        self.assertEqual(len({row[0] for row in rows[1:]}), 330)
        self.assertEqual(len({row[1] for row in rows[1:]}), 27)
        self.assertTrue(all(row[4] in lexical_ids for row in rows[1:]))
        source_ids = set()
        for source in list(overview.values)[1:]:
            source_ids.add(source[1])
            first, last = source[9:11]
            self.assertEqual(last - first + 1, source[7])
            self.assertTrue(all(row[1] == source[1] for row in rows[first - 1:last]))
        self.assertEqual(len(source_ids), 27)

    def test_valid_xlsx_archive(self):
        with zipfile.ZipFile(WORKBOOK) as archive:
            self.assertIsNone(archive.testzip())


if __name__ == "__main__":
    unittest.main()
