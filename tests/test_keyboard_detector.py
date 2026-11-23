import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata
import unittest

import pandas as pd

from src.eligibility.candidate_utils import CANDIDATE_COLUMNS, make_position_id
from src.eligibility.keyboard_detector import RULE_IDS, RULE_VERSION, detect_keyboard_candidates
from src.eligibility.mapping_detector import (
    build_candidate_counts, detect_mapping_candidates, load_mapping_rules,
)
from src.eligibility.missing_diacritics_detector import detect_missing_diacritics_candidates
from src.eligibility.vilexnorm_mapping_classifier import _exact_key_dup, _exact_key_ime, classify_mapping
from src.perturbations.keyboard import vietnamese_to_telex_raw


ROOT = Path(__file__).resolve().parents[1]


class KeyboardDetectorTests(unittest.TestCase):
    def frame(self, text):
        return pd.DataFrame([{"source_id": "0001", "canonical_draft": text, "label": 0}])

    def detect(self, text):
        return detect_keyboard_candidates(self.frame(text))

    def variants(self, text, subtype):
        out = self.detect(text)
        return [json.loads(r.candidate_variants)[0]
                for r in out.itertuples() if r.subtype == subtype]

    def test_dup_positive_exactly_plus_one(self):
        for token, expected in [("đẹp", "đẹpp"), ("ngon", "ngonn"), ("hay", "hayy")]:
            with self.subTest(token=token):
                self.assertEqual(self.variants(token, "KEY_DUP"), [expected])
                self.assertEqual(len(expected), len(token) + 1)
                self.assertTrue(_exact_key_dup(token, expected))

    def test_dup_final_accented_vowels(self):
        for token, expected in [("quá", "quáa"), ("thế", "thếe"), ("ừ", "ừu"),
                                ("Quá", "Quáa"), ("QUÁ", "QUÁA")]:
            with self.subTest(token=token):
                self.assertEqual(self.variants(token, "KEY_DUP"), [expected])

    def test_dup_barred_d_is_a_consonant(self):
        for token, expected in [("đ", "đđ"), ("Đ", "ĐĐ")]:
            with self.subTest(token=token):
                self.assertEqual(self.variants(token, "KEY_DUP"), [expected])
                self.assertTrue(_exact_key_dup(token, expected))

    def test_dup_case_preserved(self):
        self.assertEqual(self.variants("đẹp Đẹp ĐẸP đẸp", "KEY_DUP"),
                         ["đẹpp", "Đẹpp", "ĐẸPP", "đẸpp"])

    def test_dup_repeated_canonical_is_skipped(self):
        self.assertEqual(self.variants("đẹpp đẹpppp ngonn hayyyy quáaaa ĐẸPp", "KEY_DUP"), [])

    def test_dup_distinct_graphemes_same_base_retained_for_review(self):
        out = self.detect("cứu ưu ừu quáa")
        dup = out[out.subtype == "KEY_DUP"]
        self.assertEqual(dup.canonical_unit.tolist(), ["cứu", "ưu", "ừu", "quáa"])
        self.assertEqual([json.loads(v)[0] for v in dup.candidate_variants],
                         ["cứuu", "ưuu", "ừuu", "quáaa"])
        self.assertTrue(dup.review_note.str.startswith("FINAL_BASE_REPEAT_AMBIGUOUS:").all())
        self.assertEqual(set(dup.eligibility_status), {"candidate"})

    def test_dup_ambiguous_repeat_review_note_does_not_change_ime_record(self):
        out = self.detect("cứu")
        self.assertEqual(out.position_id.nunique(), 1)
        self.assertTrue(out[out.subtype == "KEY_DUP"].iloc[0].review_note)
        self.assertEqual(out[out.subtype == "KEY_IME"].iloc[0].review_note, "")
        self.assertEqual(self.variants("cứu", "KEY_IME"), ["cuwus"])

    def test_dup_no_internal_or_elongation_outputs(self):
        self.assertEqual(self.variants("ngon", "KEY_DUP"), ["ngonn"])
        for bad in ("nngon", "nggon", "ngoon", "ngonnn", "ngonnnn"):
            self.assertFalse(_exact_key_dup("ngon", bad))
        self.assertFalse(_exact_key_dup("đẹp", "đẹpppp"))
        self.assertEqual(classify_mapping("đẹp", "đẹpppp").proposed_phenomenon, "Elongation")

    def test_dup_non_alphabetic_runs_not_fragmented(self):
        self.assertTrue(self.detect("123 _ đẹp2 2đẹp mọi_người 🙂 !!!").empty)

    def test_dup_complete_residual_grapheme(self):
        token = "đẹp\u0338"
        self.assertEqual(self.variants(token, "KEY_DUP"), [token + "p\u0338"])
        self.assertEqual(self.variants(token, "KEY_IME"), [])

    def test_ime_required_frozen_pairs(self):
        # keyboard_error.md §24 specifies trowif, not the request's troiwf.
        for token, expected in [("không", "khoong"), ("trời", "trowif"), ("đẹp", "ddepj")]:
            with self.subTest(token=token):
                self.assertEqual(self.variants(token, "KEY_IME"), [expected])
                self.assertTrue(_exact_key_ime(token, expected))

    def test_ime_structural_mapping(self):
        for token, expected in [("đ", "dd"), ("ă", "aw"), ("â", "aa"), ("ê", "ee"),
                                ("ô", "oo"), ("ơ", "ow"), ("ư", "uw"), ("ưa", "uwa")]:
            with self.subTest(token=token):
                self.assertEqual(self.variants(token, "KEY_IME"), [expected])

    def test_ime_tones_at_end(self):
        for token, expected in [("nghĩ", "nghix"), ("chó", "chos"), ("phải", "phair"),
                                ("viết", "vieets"), ("mẹ", "mej"), ("bà", "baf")]:
            with self.subTest(token=token):
                self.assertEqual(self.variants(token, "KEY_IME"), [expected])

    def test_ime_frozen_cluster(self):
        for token, expected in [("thương", "thuowng"), ("người", "nguowif"),
                                ("được", "dduowcj"), ("đường", "dduowngf")]:
            with self.subTest(token=token):
                self.assertEqual(self.variants(token, "KEY_IME"), [expected])

    def test_ime_alternative_orders_and_partial_forms_not_generated(self):
        self.assertEqual(self.variants("không", "KEY_IME"), ["khoong"])
        self.assertFalse(_exact_key_ime("không", "khongo"))
        for bad in ("dđẹp", "ddep", "đepj"):
            self.assertFalse(_exact_key_ime("đẹp", bad))

    def test_ime_noop_skipped_but_dup_retained(self):
        out = self.detect("ban khong dep may")
        self.assertEqual(set(out.subtype), {"KEY_DUP"})
        self.assertEqual(len(out), 4)

    def test_ime_reuses_existing_deterministic_case_policy(self):
        self.assertEqual(self.variants("không Không KHÔNG Đẹp ĐẸP Đ Ô Trời", "KEY_IME"),
                         ["khoong", "Khoong", "KHOONG", "DDepj", "DDEPj", "DD", "OO", "Trowif"])

    def test_ime_malformed_or_foreign_tokens_not_encoded(self):
        self.assertEqual(self.variants("áè ü ñ ç ά đẹp\u0338 đẹp2", "KEY_IME"), [])

    def test_encoder_nfc_nfd_and_classifier_share_operator(self):
        for token in ("không", "trời", "đẹp", "người", "ĐƯỜNG"):
            with self.subTest(token=token):
                encoded = vietnamese_to_telex_raw(token)
                self.assertEqual(vietnamese_to_telex_raw(unicodedata.normalize("NFD", token)), encoded)
                self.assertTrue(_exact_key_ime(token, encoded))
                self.assertEqual(self.variants(token, "KEY_IME"), [encoded])

    def test_schema_status_and_provenance(self):
        out = self.detect("đẹp")
        self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        self.assertEqual(len(out), 2)
        self.assertEqual(set(out.subtype), {"KEY_DUP", "KEY_IME"})
        self.assertEqual(set(out.rule_id), set(RULE_IDS.values()))
        self.assertEqual(set(out.phenomenon), {"keyboard_error"})
        self.assertEqual(set(out.config_version), {RULE_VERSION})
        self.assertEqual(set(out.eligibility_status), {"candidate"})
        self.assertTrue((out.review_note == "").all())
        self.assertEqual(out.num_candidate_variants.tolist(), [1, 1])

    def test_same_physical_position_across_subtypes(self):
        out = self.detect("đẹp")
        self.assertEqual(out.position_id.nunique(), 1)
        self.assertEqual(out.start_char.tolist(), [0, 0])
        self.assertEqual(out.end_char.tolist(), [3, 3])
        self.assertEqual(make_position_id("s", "keyboard_error", "KEY_DUP", 0, 3),
                         make_position_id("s", "keyboard_error", "KEY_IME", 0, 3))

    def test_multiple_occurrences_are_distinct(self):
        out = self.detect("đẹp nhưng không đẹp")
        occurrences = out[out.canonical_unit == "đẹp"]
        self.assertEqual(len(occurrences), 4)
        self.assertEqual(occurrences.position_id.nunique(), 2)
        self.assertEqual(occurrences.groupby("start_char").position_id.nunique().tolist(), [1, 1])

    def test_ids_and_outputs_deterministic(self):
        df = pd.concat([self.frame("đẹp"), self.frame("không").assign(source_id="0002")])
        a = detect_keyboard_candidates(df)
        b = detect_keyboard_candidates(df.iloc[::-1])
        self.assertEqual(set(a.position_id), set(b.position_id))
        pd.testing.assert_frame_equal(a, detect_keyboard_candidates(df))

    def test_phenomenon_counts_do_not_sum_subtype_records(self):
        out = self.detect("đẹp đẹp")
        self.assertEqual(len(out), 4)
        counts = build_candidate_counts(out)
        self.assertEqual(counts.unique_positions.tolist(), [2])
        self.assertEqual(counts.unique_sources.tolist(), [1])
        subtype = build_candidate_counts(out, by_subtype=True)
        self.assertEqual(subtype.subtype.tolist(), ["KEY_DUP", "KEY_IME"])
        self.assertEqual(subtype.unique_positions.tolist(), [2, 2])

    def test_counts_variants_and_duplicate_records_do_not_multiply_positions(self):
        out = self.detect("đẹp")
        out.loc[0, "candidate_variants"] = json.dumps(["variant1", "variant2"])
        out.loc[0, "num_candidate_variants"] = 2
        counts = build_candidate_counts(pd.concat([out, out]))
        self.assertEqual(counts.unique_positions.tolist(), [1])

    def test_nfc_nfd_output_offsets(self):
        text = "🙂 ế! Không, ĐẸP; người"
        a, b = self.detect(text), self.detect(unicodedata.normalize("NFD", text))
        pd.testing.assert_frame_equal(a, b)
        for record in b.itertuples():
            self.assertEqual(record.canonical_text[record.start_char:record.end_char], record.canonical_unit)
            self.assertEqual(record.canonical_text, text)

    def test_punctuation_spacing_and_outside_text_preserved(self):
        text = '🙂 (đẹp?),\tkhông!\n  trời.'
        out = self.detect(text)
        record = out.iloc[0]
        patched = (record.canonical_text[:record.start_char]
                   + json.loads(record.candidate_variants)[0]
                   + record.canonical_text[record.end_char:])
        self.assertEqual(patched, '🙂 (đẹpp?),\tkhông!\n  trời.')
        self.assertTrue((out.canonical_text == text).all())

    def test_no_semantic_eligibility_decisions(self):
        out = self.detect("cô chờ ở cửa")
        self.assertEqual(len(out), 8)
        self.assertEqual(set(out.eligibility_status), {"candidate"})

    def test_special_tokens_and_mixed_sentence(self):
        text = "đẹp @đẹp #đẹp https://abc.vn/đẹp <URL> <USER>"
        out = self.detect(text)
        self.assertEqual(len(out), 2)
        self.assertEqual(set(out.start_char), {0})
        for text in ("@đẹp", "#đẹp", "https://abc.vn/đẹp", "<URL>", "<USER>"):
            with self.subTest(text=text):
                self.assertTrue(self.detect(text).empty)

    def test_cross_phenomenon_transformation_boundaries(self):
        rules = sum([load_mapping_rules(ROOT / "configs/perturbations" / f"{p}.yaml")
                     for p in ("teencode", "abbreviation")], [])
        frame = self.frame("không")
        out = pd.concat([detect_mapping_candidates(frame, rules),
                         detect_missing_diacritics_candidates(frame),
                         detect_keyboard_candidates(frame)])
        families = {(r.phenomenon, r.subtype): json.loads(r.candidate_variants)
                    for r in out.itertuples()}
        self.assertEqual(families[("keyboard_error", "KEY_IME")], ["khoong"])
        self.assertEqual(families[("keyboard_error", "KEY_DUP")], ["khôngg"])
        self.assertEqual(families[("missing_diacritics", "")], ["khong"])
        self.assertIn("khum", families[("teencode", "")])
        self.assertIn("ko", families[("abbreviation", "")])
        all_variants = [v for alternatives in families.values() for v in alternatives]
        self.assertEqual(len(all_variants), len(set(all_variants)))

    def test_empty_missing_and_counts_schema(self):
        for text in ("", "  ", None, float("nan"), pd.NA):
            with self.subTest(text=text):
                out = self.detect(text)
                self.assertTrue(out.empty)
                self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        self.assertEqual(list(build_candidate_counts(out, by_subtype=True).columns),
                         ["phenomenon", "subtype", "label", "unique_sources", "unique_positions"])

    def test_shared_input_validation(self):
        with self.assertRaises(ValueError):
            detect_keyboard_candidates(pd.concat([self.frame("đẹp")] * 2))
        for col, value in [("source_id", ""), ("label", 3), ("canonical_draft", 42)]:
            df = self.frame("đẹp")
            df[col] = value
            with self.subTest(col=col), self.assertRaises(ValueError):
                detect_keyboard_candidates(df)

    def test_custom_columns_and_labels(self):
        frame = pd.DataFrame([{"id": "s", "text": "đẹp", "gold": "HATE"}])
        out = detect_keyboard_candidates(frame, text_col="text", source_id_col="id", label_col="gold")
        self.assertEqual(out.label.tolist(), ["HATE", "HATE"])
        self.assertEqual(out.source_id.tolist(), ["s", "s"])

    def run_fixture(self, detectors, *, text="đẹp", configs=None):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / name for name in ("input.csv", "out.csv", "counts.csv", "subtypes.csv")]
            source, output, counts, subtype_counts = paths
            self.frame(text).to_csv(source, index=False)
            command = [sys.executable, str(ROOT / "scripts/05_run_eligibility.py"),
                       "--input", str(source), "--output", str(output),
                       "--counts-output", str(counts), "--subtype-counts-output", str(subtype_counts),
                       "--detectors", *detectors]
            if configs:
                command += ["--configs", *configs]
            proc = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            frames = [pd.read_csv(path, dtype={"source_id": str}) if path.exists() else None
                      for path in paths[1:]]
            return proc, *frames

    def test_runner_keyboard_only_without_mapping_config(self):
        proc, out, counts, subtypes = self.run_fixture(["keyboard"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(out.source_id.tolist(), ["0001", "0001"])
        self.assertEqual(counts.unique_positions.tolist(), [1])
        self.assertEqual(subtypes.unique_positions.tolist(), [1, 1])
        self.assertIn("Candidate records: 2", proc.stdout)
        self.assertIn("Unique candidate positions: 1", proc.stdout)

    def test_runner_all_four_detectors(self):
        proc, out, counts, subtypes = self.run_fixture(
            ["teencode", "abbreviation", "missing_diacritics", "keyboard"], text="không")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(out), 5)
        self.assertEqual(set(out.phenomenon), {"teencode", "abbreviation", "missing_diacritics", "keyboard_error"})
        self.assertEqual(counts.unique_positions.sum(), 4)
        self.assertEqual(set(out.eligibility_status), {"candidate"})

    def test_runner_empty_special_only_fixture(self):
        proc, out, counts, subtypes = self.run_fixture(["keyboard"], text="@đẹp <URL>")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(out.empty)
        self.assertTrue(counts.empty)
        self.assertTrue(subtypes.empty)
        self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)

    def test_runner_rejects_duplicate_selection_and_keyboard_config(self):
        for detectors, configs in [(["keyboard", "keyboard"], None),
                                   (["keyboard"], ["configs/perturbations/teencode.yaml"])]:
            with self.subTest(detectors=detectors):
                proc, out, counts, subtypes = self.run_fixture(detectors, configs=configs)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIsNone(out)


if __name__ == "__main__":
    unittest.main()
