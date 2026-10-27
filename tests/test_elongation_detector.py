import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from unittest.mock import patch

import pandas as pd
import yaml

from src.eligibility.candidate_utils import CANDIDATE_COLUMNS
from src.eligibility.elongation_detector import (
    DEFAULT_TARGET_CONFIG, detect_elongation_candidates, load_elongation_targets,
)
from src.eligibility.keyboard_detector import detect_keyboard_candidates
from src.eligibility.mapping_detector import build_candidate_counts, load_mapping_rules
from src.perturbations.elongation import elongate_final_grapheme
from src.perturbations.keyboard import duplicate_final_grapheme


ROOT = Path(__file__).resolve().parents[1]
HISTORICAL_CONFIG = ROOT / "tests/fixtures/elongation_targets_v1.yaml"


class ElongationOperatorTests(unittest.TestCase):
    def test_frozen_examples_and_determinism(self):
        examples = {"đẹp": "đẹpppp", "quá": "quáaaa", "thế": "thếeee",
                    "luôn": "luônnnn", "ừ": "ừuuu", "ơi": "ơiiii"}
        for canonical, expected in examples.items():
            with self.subTest(canonical=canonical):
                self.assertEqual(elongate_final_grapheme(canonical), expected)
                self.assertEqual(elongate_final_grapheme(canonical), expected)
                self.assertEqual(len(expected) - len(canonical), 3)
                self.assertTrue(expected.startswith(canonical))

    def test_case_and_outer_punctuation(self):
        for canonical, expected in [("Quá", "Quáaaa"), ("QUÁ", "QUÁAAA"),
                                    ("ĐẸP!", "ĐẸPPPP!"), ("(đẹp?)", "(đẹpppp?)"),
                                    ("qUá", "qUáaaa")]:
            with self.subTest(canonical=canonical):
                self.assertEqual(elongate_final_grapheme(canonical), expected)

    def test_nfd_and_complete_residual_graphemes(self):
        self.assertEqual(elongate_final_grapheme(unicodedata.normalize("NFD", "quá")), "quáaaa")
        self.assertEqual(elongate_final_grapheme("ab\u0338"), "a" + "b\u0338" * 4)
        self.assertEqual(elongate_final_grapheme("đ"), "đđđđ")

    def test_operator_does_not_apply_target_pool_or_shared_base_guard(self):
        # Operator accepts direct lexical calls outside the detector's target pool.
        self.assertEqual(elongate_final_grapheme("thế"), "thếeee")
        self.assertEqual(elongate_final_grapheme("cứu"), "cứuuuu")
        self.assertEqual(elongate_final_grapheme("ưu"), "ưuuuu")

    def test_invalid_lexical_core_returns_none(self):
        for token in ("", "!!!", "123", "đẹp2", "hai từ", "đẹp🙂", "\u0338"):
            with self.subTest(token=token):
                self.assertIsNone(elongate_final_grapheme(token))

    def test_key_dup_boundary(self):
        self.assertEqual(duplicate_final_grapheme("đẹp"), "đẹpp")
        self.assertEqual(elongate_final_grapheme("đẹp"), "đẹpppp")
        self.assertEqual(duplicate_final_grapheme("quá"), "quáa")
        self.assertEqual(elongate_final_grapheme("quá"), "quáaaa")


class ElongationConfigLoadingTests(unittest.TestCase):
    def setUp(self):
        self.config = yaml.safe_load(DEFAULT_TARGET_CONFIG.read_text(encoding="utf-8"))

    def load_fixture(self, config):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "targets.yaml"
            path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
            return load_elongation_targets(path)

    def test_load_current_and_explicit_historical_targets(self):
        loaded = load_elongation_targets()
        self.assertEqual(list(loaded.targets), self.config["targets"])
        self.assertEqual(loaded.version, "v2")
        self.assertEqual(len(set(loaded.targets)), 51)
        historical = load_elongation_targets(HISTORICAL_CONFIG)
        self.assertEqual((historical.version, len(historical.targets)), ("v1", 20))

    def test_invalid_headers_and_shapes(self):
        for update in [{"version": "v3"}, {"status": "draft"}, {"status": "frozen"}, {"phenomenon": "elongation"},
                       {"targets": None}, {"targets": "đẹp"},
                       {"targets": self.config["targets"][:-1]}, {"mappings": {"quá": ["quáaaa"]}}]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.load_fixture(self.config | update)
        with self.assertRaises(ValueError):
            self.load_fixture([])

    def test_invalid_target_entries(self):
        for replacement in (None, 1, "", " ", "đẹp quá", "đẹp2", " đẹp", {"quá": "quáaaa"}):
            config = copy.deepcopy(self.config)
            config["targets"][0] = replacement
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                self.load_fixture(config)

    def test_duplicate_nfc_casefold_targets(self):
        for replacement in ("này", "NÀY", unicodedata.normalize("NFD", "này")):
            config = copy.deepcopy(self.config)
            config["targets"][0] = replacement
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                self.load_fixture(config)

    def test_duplicate_yaml_key_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "duplicate.yaml"
            path.write_text(DEFAULT_TARGET_CONFIG.read_text(encoding="utf-8")
                            + '\nstatus: "draft"\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate YAML key"):
                load_elongation_targets(path)

    def test_target_config_not_lexical_mapping_config(self):
        with self.assertRaises(ValueError):
            load_mapping_rules(DEFAULT_TARGET_CONFIG)
        with self.assertRaises(ValueError):
            load_elongation_targets(ROOT / "configs/perturbations/teencode.yaml")


class ElongationDetectorTests(unittest.TestCase):
    def frame(self, text, *, sid="0001", label=0):
        return pd.DataFrame([{"source_id": sid, "canonical_draft": text, "label": label}])

    def detect(self, text):
        return detect_elongation_candidates(self.frame(text))

    def test_all_fifty_one_and_historical_twenty_targets(self):
        targets = load_elongation_targets().targets
        out = self.detect(" ".join(targets))
        self.assertEqual(out.canonical_unit.tolist(), list(targets))
        self.assertEqual(len(out), 51)
        old = load_elongation_targets(HISTORICAL_CONFIG).targets
        self.assertEqual(len(detect_elongation_candidates(self.frame(" ".join(old)), config_path=HISTORICAL_CONFIG)), 20)
        self.assertTrue(self.detect("dụng học lạ mùa ta yên trời thế không dịch").empty)

    def test_exact_matching_not_substrings_or_word_fragments(self):
        out = self.detect("đi điện điên xđi đi2 đi_ _đi 2đi điệ đii (đi)!")
        self.assertEqual(out.canonical_unit.tolist(), ["đi", "điên", "đi"])

    def test_case_handling(self):
        out = self.detect("quá Quá QUÁ qUá ĐẸP Đẹp")
        self.assertEqual([json.loads(v)[0] for v in out.candidate_variants],
                         ["quáaaa", "Quáaaa", "QUÁAAA", "qUáaaa", "ĐẸPPPP", "Đẹpppp"])

    def test_already_elongated_forms_never_reentered(self):
        variants = [elongate_final_grapheme(t) for t in load_elongation_targets().targets]
        for text in (" ".join(variants), " ".join(variants).upper(),
                     unicodedata.normalize("NFD", " ".join(variants)),
                     "đẹpp đẹpppp quáa quáaaa điiii ừu ưu cứu"):
            with self.subTest(text=text):
                self.assertTrue(self.detect(text).empty)

    def test_context_sensitive_targets_remain_candidates(self):
        for text in ("Hôm nay tôi đã được đi chơi", "Uống nước này đã", "Đi đi!", "Tôi đi học."):
            out = self.detect(text)
            with self.subTest(text=text):
                self.assertFalse(out.empty)
                self.assertEqual(set(out.eligibility_status), {"candidate"})
        out = self.detect("Hôm nay tôi đã được đi chơi")
        record = out[out.canonical_unit == "đã"].iloc[0]
        preview = record.canonical_text[:record.start_char] + json.loads(record.candidate_variants)[0] + record.canonical_text[record.end_char:]
        self.assertEqual(preview, "Hôm nay tôi đãaaa được đi chơi")

    def test_schema_provenance_and_one_variant(self):
        out = self.detect("đẹp quá")
        self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        for column, expected in {"phenomenon": "elongation", "subtype": "",
                                 "rule_id": "ELONG_FINAL_PLUS3", "config_version": "v2",
                                 "eligibility_status": "candidate", "num_candidate_variants": 1}.items():
            self.assertEqual(set(out[column]), {expected})
        self.assertTrue(all("human" in note for note in out.review_note))
        self.assertEqual([json.loads(v) for v in out.candidate_variants], [["đẹpppp"], ["quáaaa"]])

    def test_physical_occurrences_and_counts(self):
        out = self.detect("đẹp quá, đẹp thật")
        self.assertEqual(out.canonical_unit.tolist(), ["đẹp", "quá", "đẹp", "thật"])
        self.assertEqual(out.position_id.nunique(), 4)
        counts = build_candidate_counts(out)
        self.assertEqual(counts.unique_positions.tolist(), [4])
        self.assertEqual(counts.unique_sources.tolist(), [1])
        combined = pd.concat([out, detect_keyboard_candidates(self.frame("đẹp quá, đẹp thật"))])
        self.assertEqual(build_candidate_counts(combined).unique_positions.tolist(), [4, 4])
        keyboard = combined[combined.phenomenon == "keyboard_error"]
        self.assertEqual(build_candidate_counts(keyboard, by_subtype=True).unique_positions.tolist(), [4, 4])

    def test_nfc_nfd_offsets_punctuation_and_spacing(self):
        text = "🙂 (ĐẸP?),\tquá!\n  này."
        a, b = self.detect(text), self.detect(unicodedata.normalize("NFD", text))
        pd.testing.assert_frame_equal(a, b)
        self.assertEqual(a.canonical_unit.tolist(), ["ĐẸP", "quá", "này"])
        for row in b.itertuples():
            self.assertEqual(row.canonical_text, text)
            self.assertEqual(row.canonical_text[row.start_char:row.end_char], row.canonical_unit)
        row = a.iloc[0]
        preview = text[:row.start_char] + json.loads(row.candidate_variants)[0] + text[row.end_char:]
        self.assertEqual(preview, "🙂 (ĐẸPPPP?),\tquá!\n  này.")

    def test_residual_combining_mark_not_split_or_stripped(self):
        self.assertTrue(self.detect("đẹp\u0338 quá\u0338").empty)
        out = self.detect("đẹp\u0338 đẹp")
        self.assertEqual(out.canonical_unit.tolist(), ["đẹp"])
        self.assertEqual(out.start_char.tolist(), [5])

    def test_shared_special_token_policy(self):
        text = "đẹp @đẹp #đẹp https://x.vn/đẹp <URL> <USER> đẹp"
        out = self.detect(text)
        self.assertEqual(out.start_char.tolist(), [0, len(text) - 3])
        for text in ("@đẹp", "#đẹp", "http://x/đẹp", "https://x/đẹp", "www.x.vn/đẹp",
                     "<URL>", "<USER>", "< url >", "<user>"):
            with self.subTest(text=text):
                self.assertTrue(self.detect(text).empty)
        text = "(@đẹp),đẹp #đẹp!đẹp"
        self.assertEqual(self.detect(text).start_char.tolist(), [7, 16])

    def test_special_policy_not_expanded_to_other_entities(self):
        self.assertEqual(self.detect("đẹp@example.vn <đẹp>").start_char.tolist(), [0, 16])

    def test_config_drives_lookup_without_workbook_runtime(self):
        # Synthetic config fixture proves strings come from YAML, not detector code.
        config = yaml.safe_load(HISTORICAL_CONFIG.read_text(encoding="utf-8"))
        config["targets"][0] = "thế"
        config["provenance"]["source"] = "does-not-exist.xlsx"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "targets.yaml"
            path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
            with patch("pandas.read_excel", side_effect=AssertionError("No workbook runtime reads")):
                out = detect_elongation_candidates(self.frame("nào thế"), config_path=path)
        self.assertEqual(out.canonical_unit.tolist(), ["thế"])

    def test_deterministic_ids_and_source_order(self):
        frame = pd.concat([self.frame("đẹp đẹp", sid="a"), self.frame("quá", sid="b")])
        a = detect_elongation_candidates(frame)
        b = detect_elongation_candidates(frame.iloc[::-1])
        self.assertEqual(set(a.position_id), set(b.position_id))
        self.assertEqual(a.position_id.nunique(), 3)
        pd.testing.assert_frame_equal(a, detect_elongation_candidates(frame))

    def test_empty_missing_schema(self):
        for text in ("", " ", None, float("nan"), pd.NA):
            with self.subTest(text=text):
                out = self.detect(text)
                self.assertTrue(out.empty)
                self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        self.assertTrue(detect_elongation_candidates(self.frame("").iloc[:0]).empty)

    def test_shared_input_validation(self):
        for update in ({"source_id": ""}, {"label": 3}, {"canonical_draft": 42}):
            frame = self.frame("đẹp")
            for key, value in update.items():
                frame[key] = value
            with self.subTest(update=update), self.assertRaises(ValueError):
                detect_elongation_candidates(frame)
        with self.assertRaises(ValueError):
            detect_elongation_candidates(pd.concat([self.frame("đẹp")] * 2))

    def test_custom_columns_and_named_labels(self):
        frame = pd.DataFrame([{"id": "s", "text": "đẹp", "gold": "HATE"}])
        out = detect_elongation_candidates(frame, text_col="text", source_id_col="id", label_col="gold")
        self.assertEqual(out.source_id.tolist(), ["s"])
        self.assertEqual(out.label.tolist(), ["HATE"])

    def run_fixture(self, detectors, *, text="đẹp", configs=None):
        with tempfile.TemporaryDirectory() as tmp:
            source, output, counts, subtypes = [Path(tmp) / name for name in ("in.csv", "out.csv", "counts.csv", "subtypes.csv")]
            self.frame(text).to_csv(source, index=False)
            command = [sys.executable, "-B", str(ROOT / "scripts/05_run_eligibility.py"),
                       "--input", str(source), "--output", str(output), "--counts-output", str(counts),
                       "--subtype-counts-output", str(subtypes), "--detectors", *detectors]
            if configs:
                command += ["--configs", *configs]
            process = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            frames = [pd.read_csv(p, dtype={"source_id": str}) if p.exists() else None for p in (output, counts, subtypes)]
            if process.returncode == 0 and "elongation" in detectors:
                receipt = json.loads(output.with_suffix(".csv.elongation_receipt.json").read_text("utf-8"))
                self.assertEqual(receipt["resource_version"], "v2")
                self.assertEqual(receipt["resource_status"], "candidate")
                self.assertEqual(receipt["contextual_eligibility"], "NOT_ESTABLISHED")
                self.assertFalse(receipt["release_authorized"])
                self.assertEqual(receipt["config_sha256"], hashlib.sha256(DEFAULT_TARGET_CONFIG.read_bytes()).hexdigest())
                self.assertEqual(receipt["input"]["sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
                self.assertEqual(receipt["outputs"], {str(p.resolve()): hashlib.sha256(p.read_bytes()).hexdigest()
                                                    for p in (output, counts, subtypes)})
                self.assertEqual(receipt["context_policy"]["naturalness"], "DIAGNOSTIC_ONLY")
                for rel, digest in receipt["code_sha256"].items():
                    self.assertEqual(digest, hashlib.sha256((ROOT/rel).read_bytes()).hexdigest())
            return process, *frames

    def test_runner_elongation_only(self):
        process, out, counts, subtypes = self.run_fixture(["elongation"], text="đẹp quá, đẹp thật")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(out.source_id.tolist(), ["0001"] * 4)
        self.assertEqual(counts.unique_positions.tolist(), [4])
        self.assertEqual(subtypes.unique_positions.tolist(), [4])
        self.assertIn("Candidate records: 4", process.stdout)
        self.assertIn("Unique candidate positions: 4", process.stdout)

    def test_runner_all_five_detectors(self):
        process, out, counts, subtypes = self.run_fixture(
            ["teencode", "abbreviation", "missing_diacritics", "keyboard", "elongation"], text="không đẹp")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(len(out), 9)
        self.assertEqual(set(out.phenomenon), {"teencode", "abbreviation", "missing_diacritics", "keyboard_error", "elongation"})
        self.assertEqual(counts.unique_positions.sum(), 7)
        self.assertEqual(set(out.eligibility_status), {"candidate"})
        self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)

    def test_runner_empty_special_fixture(self):
        process, out, counts, subtypes = self.run_fixture(["elongation"], text="@đẹp <URL>")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertTrue(out.empty)
        self.assertTrue(counts.empty)
        self.assertTrue(subtypes.empty)

    def test_runner_rejects_duplicate_or_lexical_config_misuse(self):
        for detectors, configs in [(["elongation", "elongation"], None),
                                   (["elongation"], [str(DEFAULT_TARGET_CONFIG)]),
                                   (["teencode", "elongation"], [str(DEFAULT_TARGET_CONFIG)])]:
            with self.subTest(detectors=detectors):
                process, out, counts, subtypes = self.run_fixture(detectors, configs=configs)
                self.assertNotEqual(process.returncode, 0)
                self.assertIsNone(out)


if __name__ == "__main__":
    unittest.main()
