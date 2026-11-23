import json
import unittest

import pandas as pd

from src.eligibility.mapping_detector import (
    MappingRule,
    build_candidate_counts,
    detect_mapping_candidates,
)


class MappingCandidateDetectorTests(unittest.TestCase):
    def test_teencode_token_is_one_position_with_many_variants(self):
        df = pd.DataFrame(
            [
                {
                    "source_id": "test_000001",
                    "canonical_draft": "Tôi không thích người này",
                    "label": 0,
                }
            ]
        )
        rules = [
            MappingRule(
                phenomenon="teencode",
                canonical="không",
                variants=("khum", "hong", "hok", "hem"),
                rule_id="TEENCODE_KHONG",
            )
        ]

        out = detect_mapping_candidates(df, rules)

        self.assertEqual(len(out), 1)
        self.assertEqual(out.iloc[0]["canonical_unit"], "không")
        self.assertEqual(out.iloc[0]["num_candidate_variants"], 4)
        self.assertEqual(
            json.loads(out.iloc[0]["candidate_variants"]),
            ["khum", "hong", "hok", "hem"],
        )
        self.assertEqual(out.iloc[0]["eligibility_status"], "candidate")

    def test_abbreviation_multi_token_span(self):
        df = pd.DataFrame(
            [
                {
                    "source_id": "test_000002",
                    "canonical_draft": "Mọi người đi học",
                    "label": 0,
                }
            ]
        )
        rules = [
            MappingRule(
                phenomenon="abbreviation",
                canonical="mọi người",
                variants=("mn",),
                rule_id="ABBREVIATION_MOI_NGUOI",
            )
        ]

        out = detect_mapping_candidates(df, rules)

        self.assertEqual(len(out), 1)
        self.assertEqual(out.iloc[0]["canonical_unit"], "Mọi người")
        self.assertEqual(json.loads(out.iloc[0]["candidate_variants"]), ["Mn"])

    def test_does_not_match_inside_larger_word(self):
        df = pd.DataFrame(
            [
                {
                    "source_id": "test_000003",
                    "canonical_draft": "khôngg phải không",
                    "label": 0,
                }
            ]
        )
        rules = [
            MappingRule(
                phenomenon="teencode",
                canonical="không",
                variants=("khum",),
                rule_id="TEENCODE_KHONG",
            )
        ]

        out = detect_mapping_candidates(df, rules)
        self.assertEqual(len(out), 1)
        self.assertEqual(out.iloc[0]["start_char"], len("khôngg phải "))

    def test_counts_use_positions_not_number_of_variants(self):
        candidates = pd.DataFrame(
            [
                {
                    "source_id": "s1",
                    "phenomenon": "teencode",
                    "label": 0,
                    "position_id": "p1",
                },
                {
                    "source_id": "s1",
                    "phenomenon": "teencode",
                    "label": 0,
                    "position_id": "p2",
                },
                {
                    "source_id": "s2",
                    "phenomenon": "teencode",
                    "label": 0,
                    "position_id": "p3",
                },
            ]
        )

        counts = build_candidate_counts(candidates)

        self.assertEqual(counts.iloc[0]["unique_sources"], 2)
        self.assertEqual(counts.iloc[0]["unique_positions"], 3)


if __name__ == "__main__":
    unittest.main()
