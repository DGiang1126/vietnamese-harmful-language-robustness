import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata
import unittest

import pandas as pd

from src.eligibility.candidate_utils import CANDIDATE_COLUMNS
from src.eligibility.mapping_detector import detect_mapping_candidates, load_mapping_rules
from src.eligibility.missing_diacritics_detector import (
    RULE_VERSION, detect_missing_diacritics_candidates, strip_vietnamese_diacritics,
)


ROOT = Path(__file__).resolve().parents[1]


class MissingDiacriticsTests(unittest.TestCase):
    def frame(self, text):
        return pd.DataFrame([{"source_id": "test_000001", "canonical_draft": text, "label": 0}])

    def detect(self, text):
        return detect_missing_diacritics_candidates(self.frame(text))

    def test_required_positive_pairs(self):
        for canonical, variant in [("không", "khong"), ("đẹp", "dep"), ("mày", "may"),
                                   ("đ", "d"), ("Đ", "D"), ("người", "nguoi"), ("được", "duoc")]:
            with self.subTest(canonical=canonical):
                out = self.detect(canonical)
                self.assertEqual(len(out), 1)
                self.assertEqual(out.iloc[0].canonical_unit, canonical)
                self.assertEqual(json.loads(out.iloc[0].candidate_variants), [variant])
                self.assertEqual(out.iloc[0].num_candidate_variants, 1)

    def test_all_vietnamese_vowels_and_case(self):
        groups = {
            "a": "aáàảãạăắằẳẵặâấầẩẫậ",
            "e": "eéèẻẽẹêếềểễệ", "i": "iíìỉĩị",
            "o": "oóòỏõọôốồổỗộơớờởỡợ",
            "u": "uúùủũụưứừửữự", "y": "yýỳỷỹỵ",
        }
        for base, letters in groups.items():
            with self.subTest(base=base):
                self.assertEqual(strip_vietnamese_diacritics(letters), base * len(letters))
                self.assertEqual(strip_vietnamese_diacritics(letters.upper()), base.upper() * len(letters))

    def test_case_preserved(self):
        out = self.detect("không Không KHÔNG Đẹp ĐẸP")
        self.assertEqual([json.loads(v)[0] for v in out.candidate_variants],
                         ["khong", "Khong", "KHONG", "Dep", "DEP"])

    def test_noop_and_non_vietnamese_marks(self):
        self.assertTrue(self.detect("ban khong dep may 123 🙂 ü ñ ç ά").empty)
        self.assertEqual(strip_vietnamese_diacritics("ü ñ ç ά ❤️"), unicodedata.normalize("NFC", "ü ñ ç ά ❤️"))

    def test_multiple_occurrences(self):
        out = self.detect("không ... không")
        self.assertEqual(len(out), 2)
        self.assertEqual(out.position_id.nunique(), 2)
        self.assertEqual(out.start_char.tolist(), [0, 10])

    def test_full_token_not_per_character(self):
        out = self.detect("được")
        self.assertEqual(len(out), 1)
        self.assertEqual(json.loads(out.iloc[0].candidate_variants), ["duoc"])

    def test_punctuation_and_unselected_text_preserved(self):
        text = '🙂 (không?),\tđẹp!\n mày.'
        out = self.detect(text)
        self.assertEqual(out.canonical_unit.tolist(), ["không", "đẹp", "mày"])
        r = out.iloc[0]
        patched = r.canonical_text[:r.start_char] + json.loads(r.candidate_variants)[0] + r.canonical_text[r.end_char:]
        self.assertEqual(patched, '🙂 (khong?),\tđẹp!\n mày.')
        self.assertTrue(all(out.canonical_text == text))

    def test_nfc_nfd_equivalence_and_offsets(self):
        text = "🙂 ế! Không, ĐẸP; người"
        nfc = self.detect(text)
        nfd = self.detect(unicodedata.normalize("NFD", text))
        pd.testing.assert_frame_equal(nfc, nfd)
        for r in nfd.itertuples():
            self.assertEqual(r.canonical_text[r.start_char:r.end_char], r.canonical_unit)

    def test_residual_combining_marks_retained(self):
        out = self.detect("đẹp\u0338")
        self.assertEqual(len(out), 1)
        self.assertEqual(out.iloc[0].canonical_unit, "đẹp\u0338")
        self.assertEqual(json.loads(out.iloc[0].candidate_variants), ["dep\u0338"])

    def test_schema_status_and_rule_provenance(self):
        out = self.detect("cô chờ ở cửa")
        self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        self.assertEqual(len(out), 4)  # Potential ambiguity is not a semantic filter.
        self.assertEqual(set(out.eligibility_status), {"candidate"})
        self.assertEqual(set(out.phenomenon), {"missing_diacritics"})
        self.assertEqual(set(out.rule_id), {"MD_STRIP_TOKEN"})
        self.assertEqual(set(out.config_version), {RULE_VERSION})
        self.assertEqual(set(out.subtype), {""})

    def test_empty_missing_text(self):
        for text in ("", "  ", None, float("nan"), pd.NA):
            with self.subTest(text=text):
                out = self.detect(text)
                self.assertTrue(out.empty)
                self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)

    def test_input_validation_reused(self):
        with self.assertRaises(ValueError):
            detect_missing_diacritics_candidates(pd.concat([self.frame("đẹp")] * 2))
        for col, value in [("source_id", ""), ("label", 3), ("canonical_draft", 42)]:
            df = self.frame("đẹp")
            df[col] = value
            with self.subTest(col=col), self.assertRaises(ValueError):
                detect_missing_diacritics_candidates(df)

    def test_custom_columns_and_label_preserved(self):
        df = pd.DataFrame([{"id": "s1", "text": "đẹp", "gold": "HATE"}])
        out = detect_missing_diacritics_candidates(df, text_col="text", source_id_col="id", label_col="gold")
        self.assertEqual(out.iloc[0].source_id, "s1")
        self.assertEqual(out.iloc[0].label, "HATE")

    def test_ids_deterministic_across_source_order(self):
        df = pd.concat([self.frame("không"), self.frame("đẹp").assign(source_id="s2")])
        first = detect_missing_diacritics_candidates(df)
        second = detect_missing_diacritics_candidates(df.iloc[::-1])
        self.assertEqual(set(first.position_id), set(second.position_id))
        pd.testing.assert_frame_equal(self.detect("không"), self.detect("không"))

    def test_word_runs_are_not_fragmented_at_digits_or_underscore(self):
        out = self.detect("đẹp2 mọi_người")
        self.assertEqual(out.canonical_unit.tolist(), ["đẹp2", "mọi_người"])
        self.assertEqual([json.loads(v)[0] for v in out.candidate_variants], ["dep2", "moi_nguoi"])

    def test_global_special_token_filter(self):
        out = self.detect("@đẹp #không <URL> <USER> https://x.vn/được 🙂 đẹp <người>")
        self.assertEqual(out.canonical_unit.tolist(), ["đẹp", "người"])
        self.assertEqual(set(out.eligibility_status), {"candidate"})

    def test_cross_phenomenon_regression(self):
        rules = sum([load_mapping_rules(ROOT / "configs/perturbations" / f"{p}.yaml")
                     for p in ("teencode", "abbreviation")], [])
        out = pd.concat([detect_mapping_candidates(self.frame("không"), rules), self.detect("không")])
        variants = {r.phenomenon: json.loads(r.candidate_variants) for r in out.itertuples()}
        self.assertEqual(variants["missing_diacritics"], ["khong"])
        self.assertIn("khum", variants["teencode"])
        self.assertIn("ko", variants["abbreviation"])
        self.assertNotIn("khong", variants["teencode"] + variants["abbreviation"])
        self.assertEqual(out.position_id.nunique(), 3)

    def run_fixture(self, detectors, configs=None):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            src, out, counts = [folder / name for name in ("input.csv", "out.csv", "counts.csv")]
            self.frame("không").to_csv(src, index=False)
            cmd = [sys.executable, str(ROOT / "scripts/05_run_eligibility.py"),
                   "--input", str(src), "--output", str(out), "--counts-output", str(counts),
                   "--detectors", *detectors]
            if configs is not None:
                cmd += ["--configs", *configs]
            proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
            return proc, pd.read_csv(out) if out.exists() else None

    def test_runner_md_only_without_lexical_config(self):
        proc, out = self.run_fixture(["missing_diacritics"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(out.phenomenon.tolist(), ["missing_diacritics"])

    def test_runner_three_detectors(self):
        proc, out = self.run_fixture(["teencode", "abbreviation", "missing_diacritics"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(out), 3)
        self.assertEqual(set(out.eligibility_status), {"candidate"})

    def test_runner_single_lexical_detector(self):
        proc, out = self.run_fixture(["abbreviation"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(out.phenomenon.tolist(), ["abbreviation"])

    def test_runner_rejects_duplicate_or_incompatible_selection(self):
        for detectors, configs in [(["missing_diacritics", "missing_diacritics"], None),
                                   (["missing_diacritics"], ["configs/perturbations/teencode.yaml"]),
                                   (["teencode"], ["configs/perturbations/abbreviation.yaml"])]:
            with self.subTest(detectors=detectors, configs=configs):
                proc, out = self.run_fixture(detectors, configs)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIsNone(out)


if __name__ == "__main__":
    unittest.main()
