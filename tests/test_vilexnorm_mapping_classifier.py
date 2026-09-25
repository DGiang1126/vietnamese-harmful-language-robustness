import unittest

import pandas as pd

from src.eligibility.vilexnorm_mapping_classifier import (
    classify_dataframe,
    classify_mapping,
    remove_vietnamese_diacritics,
    vietnamese_to_telex_raw,
)


class ViLexNormMappingClassifierTests(unittest.TestCase):
    def assertPhenomenon(self, canonical, variant, expected):
        result = classify_mapping(canonical, variant)
        self.assertEqual(
            result.proposed_phenomenon,
            expected,
            msg=f"{canonical!r} -> {variant!r}: {result}",
        )

    def test_frozen_teencode_examples(self):
        for variant in ["khum", "hong", "hok", "hem"]:
            self.assertPhenomenon("không", variant, "Teencode Candidate")
        self.assertPhenomenon("yêu", "iu", "Teencode Candidate")

    def test_frozen_abbreviation_examples(self):
        for variant in ["k", "ko", "kh"]:
            self.assertPhenomenon("không", variant, "Abbreviation Candidate")
        for variant in ["đc", "dc"]:
            self.assertPhenomenon("được", variant, "Abbreviation Candidate")
        self.assertPhenomenon("mọi người", "mn", "Abbreviation Candidate")

    def test_missing_diacritics(self):
        self.assertEqual(remove_vietnamese_diacritics("không"), "khong")
        self.assertEqual(remove_vietnamese_diacritics("được"), "duoc")
        self.assertPhenomenon("không", "khong", "Missing Diacritics")
        self.assertPhenomenon("Đẹp", "Dep", "Missing Diacritics")

    def test_keyboard_dup_and_elongation(self):
        self.assertPhenomenon("đẹp", "đẹpp", "Keyboard Error")
        self.assertPhenomenon("quá", "quáa", "Keyboard Error")
        self.assertPhenomenon("đẹp", "đẹpppp", "Elongation")
        self.assertPhenomenon("quá", "quáaaa", "Elongation")

    def test_telex_examples_from_keyboard_rule(self):
        self.assertEqual(vietnamese_to_telex_raw("không").casefold(), "khoong")
        self.assertEqual(vietnamese_to_telex_raw("trời").casefold(), "trowif")
        self.assertEqual(vietnamese_to_telex_raw("đẹp").casefold(), "ddepj")
        self.assertEqual(vietnamese_to_telex_raw("viết").casefold(), "vieets")
        self.assertEqual(vietnamese_to_telex_raw("người").casefold(), "nguowif")
        self.assertEqual(vietnamese_to_telex_raw("đường").casefold(), "dduowngf")

        self.assertPhenomenon("không", "khoong", "Keyboard Error")
        self.assertPhenomenon("người", "nguowif", "Keyboard Error")

    def test_obfuscation(self):
        self.assertPhenomenon("mày", "m.à.y", "Obfuscation")
        self.assertPhenomenon("mẹ", "m*", "Obfuscation")
        self.assertPhenomenon("mày", "m4y", "Obfuscation")

    def test_spacing(self):
        self.assertPhenomenon("mọi người", "mọingười", "Spacing Manipulation")
        self.assertPhenomenon("hôm nay", "hômnay", "Spacing Manipulation")

    def test_mixed_examples(self):
        self.assertPhenomenon("thôi", "thoii", "Mixed")
        self.assertPhenomenon("yêu", "iuu", "Mixed")
        self.assertPhenomenon("không", "khummm", "Mixed")

    def test_social_spelling_candidates_are_not_auto_approved(self):
        result = classify_mapping("nhiều", "nhìu")
        self.assertEqual(result.proposed_phenomenon, "Teencode Candidate")

        df = pd.DataFrame(
            {
                "canonical": ["không", "yêu"],
                "variant": ["khum", "iu"],
                "review_status": ["approved", "approved"],
            }
        )
        out = classify_dataframe(df)
        self.assertTrue((out["review_status"] == "unreviewed").all())

    def test_attached_punctuation(self):
        self.assertPhenomenon("không?", "ko?", "Abbreviation Candidate")
        self.assertPhenomenon("được,", "đc,", "Abbreviation Candidate")


if __name__ == "__main__":
    unittest.main()
