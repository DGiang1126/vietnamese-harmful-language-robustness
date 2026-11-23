import unittest
from unittest.mock import patch
import pandas as pd

from src.eligibility.vilexnorm_relevance import (
    deduplicate_mappings, occurrence_statistics, relevance_audit, verify_sources,
)


def mappings(pairs):
    return pd.DataFrame([dict(canonical=c, variant=v, proposed_phenomenon="Candidate",
                             classification_reason="test", auto_confidence="medium",
                             count_total=1, count_train=1, count_dev=0, count_test=0)
                         for c, v in pairs])


def sources(sentences):
    return pd.DataFrame(dict(source_id=[f"test_{i+1:06d}" for i in range(len(sentences))],
                             canonical_draft=sentences, label=[i % 3 for i in range(len(sentences))]))


class RelevanceTests(unittest.TestCase):
    def count(self, canonical, sentences):
        return occurrence_statistics([canonical], sources(sentences))[0][canonical]

    def test_case_insensitive(self):
        self.assertEqual(self.count("không", ["Không biết"])["vihsd_source_count"], 1)

    def test_boundaries(self):
        self.assertEqual(self.count("không", ["không", "khôngg", "khôngthích"])["vihsd_source_count"], 1)

    def test_contiguous_span(self):
        self.assertEqual(self.count("người ta", ["tôi thấy người ta ở đây", "người khác nói với ta", "người taaaa", "người, ta"])["vihsd_source_count"], 1)

    def test_punctuation_dedup(self):
        out = deduplicate_mappings(mappings([("yêu", "iu"), ("Yêu,", "Iu,")]))
        self.assertEqual(len(out), 1)
        self.assertEqual(out.iloc[0].count_total, 2)
        self.assertEqual(out.iloc[0].num_raw_mapping_rows, 2)
        self.assertEqual(out.iloc[0].review_status, "unreviewed")

    def test_transformation_punctuation(self):
        out = deduplicate_mappings(mappings([("mẹ", "m*"), ("mày", "m.à.y")]))
        self.assertEqual(out.variant_core.tolist(), ["m*", "m.à.y"])

    def test_whitespace_exposed_by_shared_punctuation(self):
        out = deduplicate_mappings(mappings([("được", "đc"), ("được ,", "đc,")]))
        self.assertEqual(len(out), 1)
        self.assertEqual(out.iloc[0].canonical_core, "được")

    def test_reuse_and_unique_coverage(self):
        import src.eligibility.vilexnorm_relevance as module
        with patch.object(module, "occurrence_statistics", wraps=occurrence_statistics) as scan:
            _, relevant, summary = relevance_audit(mappings([("không", "k"), ("không", "ko"), ("không", "hong")]), sources(["không"] * 100))
            self.assertEqual(scan.call_count, 1)
            self.assertEqual(list(scan.call_args.args[0]), ["không"])
        self.assertEqual(relevant.vihsd_source_count.tolist(), [100] * 3)
        self.assertEqual(summary.iloc[0].total_vihsd_sources_covered, 100)

    def test_positions_and_labels(self):
        counts = self.count("không", ["Nó không biết không làm", "không", "không"])
        self.assertEqual(counts["vihsd_source_count"], 3)
        self.assertEqual(counts["vihsd_position_count"], 4)
        self.assertEqual([counts[f"vihsd_{l}_source_count"] for l in ["clean", "offensive", "hate"]], [1, 1, 1])

    def test_preserve_diacritics(self):
        self.assertEqual(self.count("không", ["khong"])["vihsd_source_count"], 0)

    def test_missing_draft_not_filled(self):
        self.assertEqual(self.count("không", [None, "", "  ", "không"])["vihsd_source_count"], 1)

    def test_verified_source_ids(self):
        draft = pd.DataFrame(dict(preprocessing_text=["a b", "c"], canonical_draft=["", "c"], label=[0, 1]))
        reference = pd.DataFrame(dict(free_text=["a\r\nb", "c"], label_id=[0, 1]))
        result, report = verify_sources(draft, reference, expected_rows=2)
        self.assertEqual(result.source_id.tolist(), ["test_000001", "test_000002"])
        self.assertEqual(report["empty_canonical_draft"], 1)
        with self.assertRaises(ValueError):
            verify_sources(draft, reference.iloc[::-1], expected_rows=2)
        with self.assertRaises(ValueError):
            verify_sources(draft, reference)

    def test_canonical_only_and_coverage_union(self):
        _, relevant, summary = relevance_audit(mappings([("không", "k"), ("biết", "b"), ("vợ", "vk")]), sources(["không biết vk"]))
        self.assertEqual(len(relevant), 2)
        self.assertEqual(summary.iloc[0].total_vihsd_sources_covered, 1)


if __name__ == "__main__":
    unittest.main()
