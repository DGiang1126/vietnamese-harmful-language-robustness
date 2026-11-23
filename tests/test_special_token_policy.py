import unittest
import unicodedata

import pandas as pd

from src.eligibility.candidate_utils import excluded_special_token_spans, overlaps_excluded_span
from src.eligibility.keyboard_detector import detect_keyboard_candidates
from src.eligibility.mapping_detector import MappingRule, detect_mapping_candidates
from src.eligibility.missing_diacritics_detector import detect_missing_diacritics_candidates


class SpecialTokenPolicyTests(unittest.TestCase):
    def frame(self, text):
        return pd.DataFrame([{"source_id": "s", "canonical_draft": text, "label": 0}])

    def detectors(self, frame):
        rules = [MappingRule("teencode", "đẹp", ("depz",), "test_teen"),
                 MappingRule("abbreviation", "đẹp", ("đp",), "test_abbr")]
        return [detect_mapping_candidates(frame, rules),
                detect_missing_diacritics_candidates(frame), detect_keyboard_candidates(frame)]

    def test_all_four_detectors_only_consider_outside_lexical_occurrence(self):
        frame = self.frame("đẹp @đẹp #đẹp https://x.vn/đẹp <URL> <USER> đẹp")
        for out in self.detectors(frame):
            with self.subTest(phenomena=out.phenomenon.tolist()):
                self.assertEqual(set(out.start_char), {0, len(frame.iloc[0].canonical_draft) - 3})
                self.assertEqual(set(out.canonical_unit), {"đẹp"})

    def test_all_special_categories_empty_for_every_detector(self):
        for text in ("@đẹp", "#đẹp", "http://x.vn/đẹp", "https://x.vn/đẹp", "www.x.vn/đẹp"):
            with self.subTest(text=text):
                self.assertTrue(all(out.empty for out in self.detectors(self.frame(text))))

    def test_placeholders_exclude_lexical_mapping_matches(self):
        rules = [MappingRule("teencode", "url", ("u",), "url"),
                 MappingRule("abbreviation", "user", ("usr",), "user")]
        out = detect_mapping_candidates(self.frame("<URL> <USER> < url > <user> url user"), rules)
        self.assertEqual(out.canonical_unit.tolist(), ["url", "user"])

    def test_spans_offsets_and_overlap_edges(self):
        text = "(@đẹp), #không! https://x.vn/được <URL>"
        spans = excluded_special_token_spans(text)
        self.assertEqual([text[a:b] for a, b in spans],
                         ["@đẹp", "#không", "https://x.vn/được", "<URL>"])
        start, end = spans[0]
        self.assertTrue(overlaps_excluded_span(start + 1, end, spans))
        self.assertTrue(overlaps_excluded_span(0, end + 1, spans))
        self.assertFalse(overlaps_excluded_span(end, end + 1, spans))

    def test_phrase_mapping_partial_overlap_excluded(self):
        rules = [MappingRule("abbreviation", "mọi người", ("mn",), "span")]
        out = detect_mapping_candidates(self.frame("@mọi người #mọi người https://x/mọi người mọi người"), rules)
        self.assertEqual(out.canonical_unit.tolist(), ["mọi người"])
        self.assertEqual(out.start_char.tolist(), [len("@mọi người #mọi người https://x/mọi người ")])

    def test_unicode_mentions_hashtags_and_nfd(self):
        text = "đẹp @đẹp_2 #đẹp\u0338 đẹp"
        a, b = self.detectors(self.frame(text)), self.detectors(self.frame(unicodedata.normalize("NFD", text)))
        for left, right in zip(a, b):
            pd.testing.assert_frame_equal(left, right)
            self.assertEqual(set(left.start_char), {0, len(text) - 3})

    def test_no_unapproved_email_or_arbitrary_angle_entity_policy(self):
        # Neither is a special-token category approved in global policy v1.
        text = "đẹp@example.vn <đẹp>"
        for out in self.detectors(self.frame(text)):
            lexical = out[out.canonical_unit == "đẹp"]
            self.assertEqual(set(lexical.start_char), {0, text.index("<đẹp>") + 1})

    def test_punctuation_separates_mentions_from_following_lexical_text(self):
        text = "(@đẹp),đẹp #đẹp!đẹp"
        for out in self.detectors(self.frame(text)):
            self.assertEqual(set(out.start_char), {7, 16})


if __name__ == "__main__":
    unittest.main()
