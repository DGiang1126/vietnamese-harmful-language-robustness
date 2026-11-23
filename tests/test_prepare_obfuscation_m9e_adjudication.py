"""Focused checks for M9E structural comparison and rule-based filtering."""

import json
import sys
import unittest
import zipfile
from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from prepare_obfuscation_m9e_adjudication import (  # noqa: E402
    FILES, analyze, disagreement_type, mask_rule_exclusion_reason,
    outside_target_modified, reconstruct, reviewer_agreement, sha256,
)

OUTPUT = ROOT / "data/interim/obfuscation_v2_m9e/m9e_adjudication_comparison.xlsx"


class M9EAdjudicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = analyze()
        cls.books = {name: load_workbook(path, read_only=True, data_only=True)
                     for name, path in FILES.items()}
        cls.output = load_workbook(OUTPUT, data_only=True)

    @classmethod
    def tearDownClass(cls):
        for book in cls.books.values():
            book.close()
        cls.output.close()

    def test_agreement_and_direction(self):
        self.assertEqual(reviewer_agreement("eligible", "eligible"), "AGREE")
        self.assertEqual(reviewer_agreement("eligible", "uncertain"), "DISAGREE")
        self.assertEqual(disagreement_type("rejected", "uncertain"), "UNCERTAIN_vs_REJECTED")
        self.assertEqual(disagreement_type("uncertain", "eligible"), "ELIGIBLE_vs_UNCERTAIN")

    def test_refined_mask_and_unaffected_sep(self):
        self.assertEqual(mask_rule_exclusion_reason("chửi", "OBF_MASK", "*hửi"),
                         "INITIAL_MASK_EXCLUDED")
        self.assertEqual(mask_rule_exclusion_reason("chết", "OBF_MASK", "*HẾT"),
                         "INITIAL_MASK_EXCLUDED")
        self.assertEqual(mask_rule_exclusion_reason("đĩ", "OBF_MASK", "đ*"),
                         "SHORT_TARGET_MASK_EXCLUDED")
        self.assertIsNone(mask_rule_exclusion_reason("chửi", "OBF_MASK", "chử*"))
        self.assertIsNone(mask_rule_exclusion_reason("đĩ", "OBF_SEP", "đ.ĩ"))

    def test_reconstruction_detects_wrong_sentence_and_external_change(self):
        canonical = "Nó chửi tôi"
        start, end = canonical.index("chửi"), canonical.index("chửi") + len("chửi")
        expected = reconstruct(canonical, start, end, "c*ửi")
        self.assertEqual(expected, "Nó c*ửi tôi")
        self.assertNotEqual(expected, "Nó c*ửi ta")
        self.assertTrue(outside_target_modified(canonical, "Nó c*ửi ta", start, end))
        self.assertFalse(outside_target_modified(canonical, expected, start, end))

    def test_sources_are_read_only_and_counts_reconcile(self):
        before = {name: sha256(path) for name, path in FILES.items()}
        again = analyze()
        self.assertEqual(before, {name: sha256(path) for name, path in FILES.items()})
        self.assertEqual(again["input_sha256_before"], again["input_sha256_after"])
        self.assertEqual(self.data["counts"]["raw_agreement"], {
            "LEXICAL": {"agree": 86, "disagree": 38},
            "CONTEXTUAL": {"agree": 255, "disagree": 75},
        })
        self.assertEqual(self.data["counts"]["adjudication_required"],
                         {"LEXICAL": 29, "CONTEXTUAL": 34})
        self.assertEqual(self.data["counts"]["qa_issues"], 0)

    def test_workbook_round_trip_preserves_source_and_allows_adjudication(self):
        self.assertEqual(
            self.output.sheetnames,
            [sheet["name"] for sheet in self.data["sheets"]]
        )

        review_sheets = {
            "Lexical Adjudication",
            "Contextual Adjudication",
        }
        editable_columns = {
            "final_adjudicated_decision",
            "final_adjudicated_reason",
            "adjudicators",
            "adjudication_date",
            "adjudication_notes",
        }

        for block in self.data["sheets"]:
            name = block["name"]
            sheet = self.output[name]
            actual_rows = list(sheet.values)

            self.assertEqual(actual_rows[0], tuple(block["headers"]))
            self.assertEqual(len(actual_rows) - 1, len(block["rows"]))

            for row_number, (actual, prepared) in enumerate(
                zip(actual_rows[1:], block["rows"]), start=2
            ):
                self.assertEqual(len(actual), len(prepared))

                for column, observed, expected in zip(
                    block["headers"], actual, prepared
                ):
                    if name in review_sheets and column in editable_columns:
                        continue

                    observed = None if observed == "" else observed
                    expected = None if expected == "" else expected

                    self.assertEqual(
                        observed, expected,
                        f"{name}, row {row_number}, column {column}"
                    )

            # Freeze panes are a presentation setting, not research data.
            # Require frozen header rows, regardless of the exact count.
            self.assertRegex(sheet.freeze_panes or "", r"^A(?:[2-9]|[1-9][0-9]+)$")

        for sheet_name in review_sheets:
            sheet = self.output[sheet_name]
            self.assertEqual(len(sheet.data_validations.dataValidation), 1)

        with zipfile.ZipFile(OUTPUT) as archive:
            self.assertIsNone(archive.testzip())

    def test_template_reference_columns_are_authoritative(self):
        for sheet_name, key_column, n in (
                ("Lexical Variant Review", "lexical_review_key", 7),
                ("Contextual Occurrence Review", "occurrence_id", 16)):
            header, *rows = list(self.books["template"][sheet_name].values)
            indexed = {row[header.index(key_column)]: row for row in rows}
            output_sheet = self.output["Lexical Adjudication" if n == 7
                                       else "Contextual Adjudication"]
            out_header, *out_rows = list(output_sheet.values)
            for row in out_rows:
                clean = dict(zip(header, indexed[row[0]]))
                if n == 7:
                    expected = tuple(clean[column] for column in header[:7])
                    self.assertEqual(row[:7], expected)
                else:
                    for column in ("occurrence_id", "source_id", "lexical_review_key",
                                   "target", "subtype", "variant", "label", "matched_surface",
                                   "position_id", "start_char", "end_char", "rule_id",
                                   "config_version", "final_canonical",
                                   "generated_variant_sentence"):
                        self.assertEqual(row[out_header.index(column)], clean[column])


if __name__ == "__main__":
    unittest.main()
