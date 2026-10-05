"""M9D integration checks on the approved Final Canonical input."""

import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import run_obfuscation_v2_m9d as m9d
from scripts.run_obfuscation_v2_pilot import read_frozen_sources


class ObfuscationM9DTests(unittest.TestCase):
    def test_approved_input_uses_final_not_historical_draft(self):
        frame, rows, meta, manifest = m9d.verify_final_input()
        historical, _ = read_frozen_sources()
        self.assertEqual(len(rows), 200)
        self.assertEqual(frame.source_id.tolist(), manifest["selected_source_ids"])
        self.assertEqual(frame.canonical_text.tolist(), [r["final_canonical"] for r in rows])
        self.assertTrue(all(r["review_status"] == "HUMAN_APPROVED" for r in rows))
        self.assertTrue(any(a != b for a, b in zip(frame.canonical_text, historical.canonical_text)))
        self.assertEqual(m9d.sha256(m9d.FINAL), meta["outputs"][m9d.rel(m9d.FINAL)])

    def test_rejects_mismatched_final_hash(self):
        meta = json.loads(m9d.FINAL_META.read_text(encoding="utf-8"))
        meta["outputs"][m9d.rel(m9d.FINAL)] = "0" * 64
        with tempfile.TemporaryDirectory() as directory:
            bad_meta = Path(directory) / "metadata.json"
            bad_meta.write_text(json.dumps(meta), encoding="utf-8")
            with patch.object(m9d, "FINAL_META", bad_meta):
                with self.assertRaisesRegex(ValueError, "hash/readiness"):
                    m9d.verify_final_input()

    def test_same_variant_spelling_with_changed_context_requires_review(self):
        base = {"source_id": "test_000001", "final_canonical": "ngu", "position_id": "p1",
                "start_char": 0, "end_char": 3, "matched_surface": "ngu", "subtype": "OBF_SEP",
                "rule_id": "OBF_SEP_ALL_INTERNAL", "target": "ngu", "variant": "n.g.u",
                "generated_text": "n.g.u"}
        key = ("ngu", "OBF_SEP", "n.g.u")
        review = {key: {"review_status": "provisionally_valid", "review_reason": "reviewed",
                        "reviewer": "Reviewer", "reason_recovery_status": "", "occurrence_count": 1,
                        "occurrence_refs": [{"source_id": "test_000001", "position_id": "p1",
                                             "start_char": 0, "end_char": 3,
                                             "matched_surface": "ngu"}]}}
        exact = m9d.review_reuse_rows({key: [base]}, {key: [dict(base)]}, review)[0]
        self.assertEqual(exact["classification"], "EXACT_CONTEXT_EQUIVALENT")
        self.assertTrue(exact["potential_review_reuse"])
        changed = dict(base, final_canonical="ngu!", generated_text="n.g.u!")
        result = m9d.review_reuse_rows({key: [base]}, {key: [changed]}, review)[0]
        self.assertEqual(result["classification"], "VARIANT_MATCH_CONTEXT_CHANGED")
        self.assertFalse(result["potential_review_reuse"])

    def test_frozen_outputs_reproduce_and_refuse_overwrite(self):
        official = m9d.DEFAULT_OUTPUT
        with tempfile.TemporaryDirectory() as directory:
            result = m9d.run(Path(directory) / "fresh")
            summary = result["summary"]
            self.assertEqual(summary["total_sources"], 200)
            self.assertEqual(summary["generated_variant_occurrences"], 330)
            self.assertEqual(summary["review_reuse_classification_counts"]["UNCERTAIN_MATCH"], 0)
            for name in m9d.OUTPUTS[:6]:
                fresh = Path(directory) / "fresh" / name
                expected = official / name
                self.assertEqual(hashlib.sha256(fresh.read_bytes()).hexdigest(),
                                 hashlib.sha256(expected.read_bytes()).hexdigest(), name)
            with self.assertRaises(FileExistsError):
                m9d.run(Path(directory) / "fresh")
            with (Path(directory) / "fresh" / "m9d_generated_variants.csv").open(
                    encoding="utf-8-sig", newline="") as stream:
                generated = list(csv.DictReader(stream))
            self.assertEqual(len(generated), 330)
            self.assertTrue(all(r["technical_status"] == "candidate" for r in generated))


if __name__ == "__main__":
    unittest.main()
