import unittest
import unicodedata

import pandas as pd

from src.eligibility.vilexnorm_mapping_classifier import (
    _shared_edge_punctuation_removed,
    normalize_for_structure,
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

    def test_updated_boundary_examples(self):
        self.assertPhenomenon("làm", "lm", "Abbreviation Candidate")
        self.assertPhenomenon("vợ", "vk", "Teencode Candidate")
        self.assertPhenomenon("với", "vs", "Teencode Candidate")

    def test_structural_shortening_examples(self):
        pairs = [("làm", "lm"), ("nhiều", "nhìu"), ("Cười", "Cừi"),
                 ("tiếp", "típ"), ("muốn", "mún"), ("điểm", "đỉm"),
                 ("người", "ngừi"), ("hiểu", "hỉu"), ("buồn", "bùn"),
                 ("tuổi", "tủi"), ("người ta", "ngta"), ("mọi người", "mn"),
                 ("người yêu", "ny"), ("anh em", "ae"),
                 ("sinh viên", "sn"), ("thương", "thung")]
        for canonical, variant in pairs:
            with self.subTest(canonical=canonical, variant=variant):
                self.assertPhenomenon(canonical, variant, "Abbreviation Candidate")

    def test_structural_normalization(self):
        self.assertEqual(normalize_for_structure(" ĐIỂM\tNGƯỜI \n"), "diemnguoi")
        self.assertEqual(normalize_for_structure(unicodedata.normalize("NFD", "NHIỀU")), "nhieu")
        self.assertPhenomenon(unicodedata.normalize("NFD", "nhiều"),
                             unicodedata.normalize("NFD", "nhìu"), "Abbreviation Candidate")

    def test_confidence_policy(self):
        for canonical, variant, confidence in [
            ("nhiều", "nhìu", "medium"), ("người ta", "ngta", "medium"),
            ("vợ", "vk", "high"), ("không", "ko", "high"),
            ("không", "khong", "high"), ("mày", "m4y", "high"),
            ("mèo", "chó", "low"), ("đẹp", "đẹppp", "low"),
        ]:
            with self.subTest(canonical=canonical, variant=variant):
                self.assertEqual(classify_mapping(canonical, variant).auto_confidence, confidence)

    def test_abbreviation_generalizes_beyond_examples(self):
        for canonical, variant in [("bạn", "bn"), ("biết", "bt"),
                                   ("sinh viên", "sv"), ("học sinh", "hs")]:
            with self.subTest(canonical=canonical, variant=variant):
                self.assertPhenomenon(canonical, variant, "Abbreviation Candidate")

    def test_uncertain_alphabetic_mappings_need_review(self):
        for canonical, variant in [("mèo", "chó"), ("làm", "lx"),
                                   ("bạn", "bx"), ("vợ", "vz"),
                                   ("làm", "am"), ("không", "hông"),
                                   ("bạn", "nb")]:
            with self.subTest(canonical=canonical, variant=variant):
                self.assertPhenomenon(canonical, variant, "Needs Review")

    def test_updated_boundary_with_case_and_punctuation(self):
        self.assertPhenomenon("LÀM?", "LM?", "Abbreviation Candidate")
        self.assertPhenomenon("VỢ,", "VK,", "Teencode Candidate")
        self.assertPhenomenon("VỚI!", "VS!", "Teencode Candidate")

    def test_all_proposals_remain_unreviewed(self):
        df = pd.DataFrame({
            "canonical": ["làm", "vợ", "với", "mèo", "nhiều"],
            "variant": ["lm", "vk", "vs", "chó", "nhìu"],
            "review_status": ["approved"] * 5,
        })
        out = classify_dataframe(df)
        self.assertTrue((out["review_status"] == "unreviewed").all())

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
        result = classify_mapping("với", "vs")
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

    def test_shared_edge_punctuation(self):
        cases = [
            ("không?", "ko?", ("không", "ko")),
            ("được,", "đc,", ("được", "đc")),
            ("mẹ", "m*", ("mẹ", "m*")),
            ("mày", "m4y", ("mày", "m4y")),
            ("mày", "m.à.y", ("mày", "m.à.y")),
            ("“(mẹ?!)”", "“(m*?!)”", ("mẹ", "m*")),
            ("mẹ", "*ẹ", ("mẹ", "*ẹ")),
            ("mẹ?", "m*!", ("mẹ?", "m*!")),
            ("?mẹ", "m*?", ("?mẹ", "m*?")),
            ("mẹ?", "mẹ", ("mẹ?", "mẹ")),
            ("mẹ?", "m*??", ("mẹ", "m*?")),
            ("🙂mẹ🙂", "🙂m*🙂", ("🙂mẹ🙂", "🙂m*🙂")),
            ("", "*", ("", "*")),
            ("?", "??", ("", "?")),
            ("?!", "?!", ("", "")),
        ]
        for canonical, variant, expected in cases:
            with self.subTest(canonical=canonical, variant=variant):
                self.assertEqual(
                    _shared_edge_punctuation_removed(canonical, variant), expected
                )

    def test_edge_masks_remain_unreviewed(self):
        df = pd.DataFrame({
            "canonical": ["mẹ", "mẹ", "“mẹ?”"],
            "variant": ["m*", "*ẹ", "“m*?”"],
        })
        out = classify_dataframe(df)
        self.assertTrue((out["proposed_phenomenon"] == "Obfuscation").all())
        self.assertTrue((out["classification_reason"] == "OBF_MASK_SINGLE_POSITION").all())
        self.assertTrue((out["review_status"] == "unreviewed").all())


if __name__ == "__main__":
    unittest.main()
