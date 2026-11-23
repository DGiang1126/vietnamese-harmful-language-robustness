"""Lock the final Human Review pools; no Spacing operator/detector involved."""
from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "configs/perturbations"
SOURCE_SHA256 = "76bafe3a8da96ce46ece872f6a216e92726e0dbe2ed9bd3ebfc89b2f3bea8076"


class SpacingConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.split = yaml.safe_load((CONFIGS / "spacing_split_targets.yaml").read_text(encoding="utf-8"))
        cls.merge = yaml.safe_load((CONFIGS / "spacing_merge.yaml").read_text(encoding="utf-8"))

    def test_frozen_headers(self):
        for subtype, config in (("SPLIT", self.split), ("MERGE", self.merge)):
            with self.subTest(subtype=subtype):
                self.assertEqual(config["version"], "v1")
                self.assertEqual(config["status"], "frozen")
                self.assertEqual(config["phenomenon"], "Spacing Manipulation")
                self.assertEqual(config["subtype"], subtype)

    def test_exact_approved_split_targets_without_observed_forms(self):
        targets = self.split["targets"]
        self.assertEqual(targets, ["chó", "xác", "ngu"])
        self.assertEqual(len(targets), 3)
        self.assertEqual(len(set(targets)), 3)
        self.assertTrue(all(isinstance(t, str) and t.strip() for t in targets))
        self.assertFalse({"ch ó", "x á c", "n g u", "ng u"}.intersection(targets))

    def test_exact_approved_merge_spans_and_rejected_absent(self):
        spans = self.merge["spans"]
        self.assertEqual(spans, ["1 tháng", "chia tay", "con chó"])
        self.assertEqual(len(spans), 3)
        self.assertEqual(len(set(spans)), 3)
        self.assertTrue(all(isinstance(s, str) and s.strip() for s in spans))
        self.assertNotIn("mà tui", spans)
        self.assertFalse({"1tháng", "chiatay", "conchó", "màtui"}.intersection(spans))

    def test_canonical_resource_structure_only(self):
        for list_key, config in (("targets", self.split), ("spans", self.merge)):
            with self.subTest(list_key=list_key):
                self.assertEqual(set(config), {
                    "version", "status", "phenomenon", "subtype", "provenance", list_key,
                })
                self.assertTrue(all(isinstance(unit, str) for unit in config[list_key]))

    def test_source_provenance_and_review_counts(self):
        for config, sheet, source_range, unit, reviewed, approved, rejected in (
            (self.split, "SPLIT Review", "A4:Q7", "targets", 3, 3, 0),
            (self.merge, "MERGE Review", "A4:Q8", "spans", 4, 3, 1),
        ):
            with self.subTest(sheet=sheet):
                provenance = config["provenance"]
                self.assertEqual(provenance["source"], "data/interim/spacing_target_review_final.xlsx")
                self.assertEqual(provenance["sheet"], sheet)
                self.assertEqual(provenance["source_range"], source_range)
                self.assertEqual(provenance["source_sha256"], SOURCE_SHA256)
                self.assertEqual(provenance["reviewer"], "Đỗ Đông Giang")
                self.assertEqual(provenance["review_date"], "2026-09-29")
                self.assertEqual(provenance["selection"], "review_status == approved")
                self.assertEqual(provenance[f"reviewed_{unit}"], reviewed)
                self.assertEqual(provenance[f"approved_{unit}"], approved)
                self.assertEqual(provenance[f"rejected_{unit}"], rejected)
                self.assertEqual(reviewed, approved + rejected)
                self.assertEqual(len(config[unit]), approved)


if __name__ == "__main__":
    unittest.main()
