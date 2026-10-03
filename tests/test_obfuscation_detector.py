import copy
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
from src.eligibility.elongation_detector import detect_elongation_candidates
from src.eligibility.keyboard_detector import detect_keyboard_candidates
from src.eligibility.mapping_detector import (
    build_candidate_counts, detect_mapping_candidates, load_mapping_rules,
)
from src.eligibility.missing_diacritics_detector import detect_missing_diacritics_candidates
from src.eligibility.obfuscation_detector import (
    DEFAULT_LEET_CONFIG, DEFAULT_TARGET_CONFIG, detect_obfuscation_candidates,
    load_obfuscation_leet_config, load_obfuscation_target_config,
)
from src.perturbations.keyboard import alphabetic_graphemes
from src.perturbations.obfuscation import (
    MASK_SYMBOL, SEPARATORS, leet_variants, mask_variants, separator_variants,
)


ROOT = Path(__file__).resolve().parents[1]


class ObfuscationOperatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mappings = load_obfuscation_leet_config().symbol_mappings

    def test_sep_every_internal_boundary_and_frozen_set(self):
        self.assertEqual(SEPARATORS, (".", "-", "_"))
        self.assertEqual(separator_variants("địt"), ["đ.ị.t", "đ-ị-t", "đ_ị_t"])
        self.assertEqual(separator_variants("ngu"), ["n.g.u", "n-g-u", "n_g_u"])
        self.assertEqual(separator_variants("đẹp"), ["đ.ẹ.p", "đ-ẹ-p", "đ_ẹ_p"])
        self.assertFalse({"đ.ịt", "đị.t", "đ*ị*t", "ng u"}.intersection(separator_variants("địt")))

    def test_sep_single_grapheme_has_no_boundary(self):
        for token in ("a", "ẹ", "b\u0338", ""):
            with self.subTest(token=token):
                self.assertEqual(separator_variants(token), [])

    def test_leet_frozen_examples_and_accent_lookup(self):
        examples = {"không": ["kh0ng"], "mẹ": ["m3"], "địt": ["đ1t", "đ!t", "đị7"],
                    "mãi": ["m4i", "mã1", "mã!"], "đẹp": ["đ3p"]}
        for canonical, expected in examples.items():
            with self.subTest(canonical=canonical):
                self.assertEqual(leet_variants(canonical, self.mappings), expected)

    def test_leet_exactly_one_grapheme_changed_per_variant(self):
        for token in ("mãi", "aeiost", "mẹ", "địt"):
            original = alphabetic_graphemes(token)
            variants = leet_variants(token, self.mappings)
            self.assertEqual(len(variants), len(set(variants)))
            for variant in variants:
                self.assertEqual(len(variant), len(original))
                self.assertEqual(sum(a != b for a, b in zip(original, variant)), 1)
        self.assertNotIn("m41", leet_variants("mãi", self.mappings))

    def test_leet_only_approved_pairs_and_no_alpha_or_mixed_forms(self):
        self.assertEqual(leet_variants("abgus", self.mappings), ["4bgus", "abgu5"])
        self.assertEqual(leet_variants("bgux", self.mappings), [])
        variants = leet_variants("địt", self.mappings)
        self.assertFalse({"djt", "d!t", "đ.i.t", "đ*t"}.intersection(variants))
        replacements = {char for variant in leet_variants("aeiost", self.mappings)
                        for char in variant if not char.isalpha()}
        self.assertEqual(replacements, {"4", "3", "1", "!", "0", "5", "7"})

    def test_mask_all_single_positions_and_no_multiple_masks(self):
        self.assertEqual(MASK_SYMBOL, "*")
        self.assertEqual(mask_variants("địt"), ["*ịt", "đ*t", "đị*"])
        self.assertEqual(mask_variants("mẹ"), ["*ẹ", "m*"])
        for variant in mask_variants("địt"):
            self.assertEqual(variant.count("*"), 1)
        self.assertNotIn("***", mask_variants("địt"))

    def test_mask_one_grapheme_is_technical_proposal_not_min_length_filtered(self):
        self.assertEqual(mask_variants("a"), ["*"])
        self.assertEqual(mask_variants("ẹ"), ["*"])
        self.assertEqual(mask_variants(""), [])

    def test_nfc_nfd_case_and_determinism(self):
        for token in ("địt", "mẹ", "KHÔNG", "ĐỊT"):
            nfd = unicodedata.normalize("NFD", token)
            for operation in (separator_variants, mask_variants,
                              lambda text: leet_variants(text, self.mappings)):
                with self.subTest(token=token, operation=operation):
                    self.assertEqual(operation(token), operation(nfd))
                    self.assertEqual(operation(token), operation(token))
        self.assertEqual(leet_variants("KHÔNG", self.mappings), ["KH0NG"])
        self.assertEqual(leet_variants("ĐỊT", self.mappings), ["Đ1T", "Đ!T", "ĐỊ7"])

    def test_complete_residual_graphemes_preserved_or_replaced_whole(self):
        self.assertEqual(separator_variants("ai\u0338"), ["a.i\u0338", "a-i\u0338", "a_i\u0338"])
        self.assertEqual(leet_variants("ai\u0338", self.mappings), ["4i\u0338", "a1", "a!"])
        self.assertEqual(mask_variants("ai\u0338"), ["*i\u0338", "a*"])

    def test_non_alphabetic_cores_not_transformed(self):
        for token in ("123", "đẹp2", "đ_ẹp", "hai từ", "🙂", "\u0301", ""):
            with self.subTest(token=token):
                self.assertEqual(separator_variants(token), [])
                self.assertEqual(leet_variants(token, self.mappings), [])
                self.assertEqual(mask_variants(token), [])

    def test_operator_rejects_invalid_mapping_transformations(self):
        for replacements in (["j"], ["/\\"], [" "], ["*"], ["."], ["-"], ["_"], ["\u0301"]):
            with self.subTest(replacements=replacements), self.assertRaises(ValueError):
                leet_variants("i", {"i": replacements})


class ObfuscationConfigTests(unittest.TestCase):
    def setUp(self):
        self.config = yaml.safe_load(DEFAULT_LEET_CONFIG.read_text(encoding="utf-8"))

    def load_fixture(self, config):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "leet.yaml"
            path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
            return load_obfuscation_leet_config(path)

    def test_exact_frozen_pairs_and_provenance(self):
        config = load_obfuscation_leet_config()
        pairs = {(base, v) for base, variants in config.symbol_mappings.items() for v in variants}
        self.assertEqual(pairs, {("a", "4"), ("e", "3"), ("i", "1"), ("i", "!"),
                                 ("o", "0"), ("s", "5"), ("t", "7")})
        self.assertEqual(config.version, "v1")
        with self.assertRaises(TypeError):
            config.symbol_mappings["a"] = ("@",)

    def test_invalid_headers_and_non_character_config(self):
        for update in ({"version": "v2"}, {"status": "draft"}, {"phenomenon": "obfuscation"},
                       {"subtype": "SUB_ALPHA"}, {"mappings": {"vô": ["zô"]}}, {"targets": ["đẹp"]}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.load_fixture(self.config | update)
        for config in ([], None):
            with self.subTest(config=config), self.assertRaises(ValueError):
                self.load_fixture(config)
        with self.assertRaises(ValueError):
            load_mapping_rules(DEFAULT_LEET_CONFIG)

    def test_invalid_mapping_shapes_keys_and_replacements(self):
        for mappings in (None, {}, [], {"i": "!"}, {"i": []}, {"i": [None]},
                         {"i": [1]}, {"i": ["!"] * 2}, {"ị": ["!"]}, {"I": ["!"]},
                         {"i": ["j"]}, {"i": ["/\\"]}, {"i": ["*"]}, {"i": [" "]}):
            with self.subTest(mappings=mappings), self.assertRaises(ValueError):
                self.load_fixture(self.config | {"symbol_mappings": mappings})

    def test_duplicate_yaml_keys_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "leet.yaml"
            path.write_text(DEFAULT_LEET_CONFIG.read_text(encoding="utf-8")
                            + '\nstatus: "draft"\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate YAML key"):
                load_obfuscation_leet_config(path)


class ObfuscationDetectorTests(unittest.TestCase):
    def frame(self, text, *, sid="0001", label=0):
        return pd.DataFrame([{"source_id": sid, "canonical_draft": text, "label": label}])

    def detect(self, text):
        return detect_obfuscation_candidates(self.frame(text))

    def families(self, output):
        return {row.subtype: json.loads(row.candidate_variants) for row in output.itertuples()}

    def test_three_subtypes_exact_variants_same_token(self):
        out = self.detect("địt")
        self.assertEqual(self.families(out), {
            "OBF_SEP": ["đ.ị.t", "đ-ị-t", "đ_ị_t"],
            "OBF_SUB_LEET": ["đ1t", "đ!t", "đị7"],
            "OBF_MASK": ["*ịt", "đ*t", "đị*"],
        })
        self.assertEqual(out.position_id.nunique(), 1)
        self.assertEqual(len(out), 3)

    def test_multiple_variants_not_character_severity_positions(self):
        out = self.detect("mãi mãi")
        self.assertEqual(len(out), 6)
        self.assertEqual(out.position_id.nunique(), 2)
        self.assertEqual(set(out.num_candidate_variants), {3})
        self.assertEqual(build_candidate_counts(out).unique_positions.tolist(), [2])
        subtype_counts = build_candidate_counts(out, by_subtype=True)
        self.assertEqual(dict(zip(subtype_counts.subtype, subtype_counts.unique_positions)),
                         {"OBF_SEP": 2, "OBF_SUB_LEET": 2, "OBF_MASK": 2})
        duplicated = pd.concat([out, out])
        self.assertEqual(build_candidate_counts(duplicated).unique_positions.tolist(), [2])

    def test_one_grapheme_and_no_heuristic_filter(self):
        out = self.detect("a x")
        self.assertEqual(out.subtype.tolist(), ["OBF_SUB_LEET", "OBF_MASK", "OBF_MASK"])
        masks = out[out.subtype == "OBF_MASK"]
        self.assertEqual([json.loads(v) for v in masks.candidate_variants], [["*"], ["*"]])
        self.assertEqual(set(masks.eligibility_status), {"candidate"})
        self.assertTrue(all("recognizability" in v for v in masks.review_note))

    def test_no_harmful_word_or_label_filter(self):
        reference = self.detect("bàn cây")
        self.assertFalse(reference.empty)
        for label in (0, 1, 2, "CLEAN", "OFFENSIVE", "HATE"):
            out = detect_obfuscation_candidates(self.frame("bàn cây", label=label))
            self.assertEqual(out.candidate_variants.tolist(), reference.candidate_variants.tolist())
            self.assertEqual(set(out.eligibility_status), {"candidate"})
            self.assertEqual(set(out.label), {label})

    def test_exact_schema_and_subtype_provenance(self):
        out = self.detect("đẹp")
        self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        self.assertEqual(set(out.phenomenon), {"obfuscation"})
        self.assertEqual(set(out.eligibility_status), {"candidate"})
        self.assertEqual(dict(zip(out.subtype, out.config_version)), {
            "OBF_SEP": "rules/obfuscation/v1", "OBF_MASK": "rules/obfuscation/v1", "OBF_SUB_LEET": "v1",
        })
        self.assertEqual(set(out.rule_id), {"OBF_SEP_ALL_INTERNAL", "OBF_SUB_LEET_SINGLE_GRAPHEME", "OBF_MASK_ASTERISK"})
        for row in out.itertuples():
            self.assertEqual(len(json.loads(row.candidate_variants)), row.num_candidate_variants)

    def test_nfc_nfd_case_offsets_and_sentence_punctuation(self):
        text = "🙂 (ĐỊT!),\tMẹ?\n  không."
        nfc, nfd = self.detect(text), self.detect(unicodedata.normalize("NFD", text))
        pd.testing.assert_frame_equal(nfc, nfd)
        for row in nfd.itertuples():
            self.assertEqual(row.canonical_text, text)
            self.assertEqual(text[row.start_char:row.end_char], row.canonical_unit)
        sep = nfc[(nfc.canonical_unit == "ĐỊT") & (nfc.subtype == "OBF_SEP")].iloc[0]
        sentence = text[:sep.start_char] + json.loads(sep.candidate_variants)[0] + text[sep.end_char:]
        self.assertEqual(sentence, "🙂 (Đ.Ị.T!),\tMẹ?\n  không.")
        leet = nfc[(nfc.canonical_unit == "Mẹ") & (nfc.subtype == "OBF_SUB_LEET")].iloc[0]
        self.assertEqual(json.loads(leet.candidate_variants), ["M3"])

    def test_grapheme_offsets_retain_residual_combining_sequence(self):
        out = self.detect("ai\u0338 đẹp")
        first = out[out.start_char == 0]
        self.assertEqual(set(first.end_char), {3})
        self.assertEqual(set(first.canonical_unit), {"ai\u0338"})
        self.assertEqual(self.families(first)["OBF_SUB_LEET"], ["4i\u0338", "a1", "a!"])

    def test_non_alphabetic_word_runs_not_fragmented(self):
        for text in ("123", "đẹp2", "_đẹp", "đẹp_", "kh0ng", "đ_ị_t", "🙂 !!!"):
            with self.subTest(text=text):
                self.assertTrue(self.detect(text).empty)

    def test_special_tokens_and_placeholders_excluded(self):
        text = "đẹp @đẹp #đẹp https://x.vn/đẹp <URL> <USER> đẹp"
        out = self.detect(text)
        self.assertEqual(set(out.start_char), {0, len(text) - 3})
        for text in ("@đẹp", "#đẹp", "http://x/đẹp", "https://x/đẹp", "www.x.vn/đẹp",
                     "<URL>", "<USER>", "< url >", "<user>"):
            with self.subTest(text=text):
                self.assertTrue(self.detect(text).empty)
        text = "(@đẹp),đẹp #đẹp!đẹp"
        self.assertEqual(set(self.detect(text).start_char), {7, 16})

    def test_deterministic_ids_and_keyboard_counting_regression(self):
        frame = pd.concat([self.frame("đẹp đẹp", sid="a"), self.frame("quá", sid="b")])
        a, b = detect_obfuscation_candidates(frame), detect_obfuscation_candidates(frame.iloc[::-1])
        self.assertEqual(set(a.position_id), set(b.position_id))
        pd.testing.assert_frame_equal(a, detect_obfuscation_candidates(frame))
        keyboard = detect_keyboard_candidates(frame)
        combined = pd.concat([a, keyboard])
        counts = build_candidate_counts(combined)
        self.assertEqual(dict(zip(counts.phenomenon, counts.unique_positions)), {"obfuscation": 3, "keyboard_error": 3})
        self.assertEqual(build_candidate_counts(keyboard, by_subtype=True).unique_positions.tolist(), [3, 3])

    def test_config_supplies_mappings_no_workbook_runtime(self):
        config = yaml.safe_load(DEFAULT_LEET_CONFIG.read_text(encoding="utf-8"))
        # Synthetic fixture only; no modifications to the actual frozen file.
        config["symbol_mappings"] = {"b": ["8"]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "leet.yaml"
            path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
            with patch("pandas.read_excel", side_effect=AssertionError("No workbook runtime read")):
                out = detect_obfuscation_candidates(self.frame("ab"), config_path=path)
        self.assertEqual(self.families(out)["OBF_SUB_LEET"], ["a8"])

    def test_empty_missing_input_and_shared_validation(self):
        for text in ("", " ", None, float("nan"), pd.NA):
            with self.subTest(text=text):
                out = self.detect(text)
                self.assertTrue(out.empty)
                self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        self.assertTrue(detect_obfuscation_candidates(self.frame("").iloc[:0]).empty)
        for update in ({"source_id": ""}, {"label": 3}, {"canonical_draft": 42}):
            frame = self.frame("đẹp")
            for key, value in update.items():
                frame[key] = value
            with self.subTest(update=update), self.assertRaises(ValueError):
                detect_obfuscation_candidates(frame)
        with self.assertRaises(ValueError):
            detect_obfuscation_candidates(pd.concat([self.frame("đẹp")] * 2))

    def test_custom_columns_and_named_labels(self):
        frame = pd.DataFrame([{"id": "s", "text": "đẹp", "gold": "HATE"}])
        out = detect_obfuscation_candidates(frame, source_id_col="id", text_col="text", label_col="gold")
        self.assertEqual(set(out.source_id), {"s"})
        self.assertEqual(set(out.label), {"HATE"})

    def test_cross_phenomenon_generation_boundaries(self):
        frame = self.frame("không đẹp địt ngu")
        rules = sum([load_mapping_rules(ROOT / "configs/perturbations" / f"{p}.yaml")
                     for p in ("teencode", "abbreviation")], [])
        out = pd.concat([detect_mapping_candidates(frame, rules), detect_missing_diacritics_candidates(frame),
                         detect_keyboard_candidates(frame), detect_elongation_candidates(frame),
                         detect_obfuscation_candidates(frame)])
        families = {(r.canonical_unit, r.phenomenon, r.subtype): json.loads(r.candidate_variants)
                    for r in out.itertuples()}
        for key, expected in {
            ("không", "teencode", ""): "khum", ("không", "abbreviation", ""): "ko",
            ("không", "missing_diacritics", ""): "khong", ("không", "keyboard_error", "KEY_IME"): "khoong",
            ("đẹp", "keyboard_error", "KEY_DUP"): "đẹpp", ("đẹp", "elongation", ""): "đẹpppp",
            ("không", "obfuscation", "OBF_SUB_LEET"): "kh0ng", ("địt", "obfuscation", "OBF_SUB_LEET"): "đ!t",
            ("địt", "obfuscation", "OBF_MASK"): "đ*t", ("địt", "obfuscation", "OBF_SEP"): "đ.ị.t",
            ("ngu", "obfuscation", "OBF_SEP"): "n.g.u",
        }.items():
            self.assertIn(expected, families[key])
        all_obfuscation = [v for key, values in families.items() if key[1] == "obfuscation" for v in values]
        self.assertFalse({"ng u", "d!t", "djt", "đ.i.t", "***"}.intersection(all_obfuscation))

    def run_fixture(self, detectors, *, text="địt", configs=None):
        with tempfile.TemporaryDirectory() as tmp:
            source, output, counts, subtypes = [Path(tmp) / name for name in ("in.csv", "out.csv", "counts.csv", "subtypes.csv")]
            self.frame(text).to_csv(source, index=False)
            command = [sys.executable, str(ROOT / "scripts/05_run_eligibility.py"),
                       "--input", str(source), "--output", str(output), "--counts-output", str(counts),
                       "--subtype-counts-output", str(subtypes), "--detectors", *detectors]
            if configs:
                command += ["--configs", *configs]
            process = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            frames = [pd.read_csv(p, dtype={"source_id": str}) if p.exists() else None for p in (output, counts, subtypes)]
            return process, *frames

    def test_runner_obfuscation_standalone_records_vs_positions(self):
        process, out, counts, subtypes = self.run_fixture(["obfuscation"])
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(len(out), 3)
        self.assertEqual(out.source_id.tolist(), ["0001"] * 3)
        self.assertEqual(counts.unique_positions.tolist(), [1])
        self.assertEqual(subtypes.unique_positions.tolist(), [1, 1, 1])
        self.assertIn("Candidate records: 3", process.stdout)
        self.assertIn("Unique candidate positions: 1", process.stdout)

    def test_runner_combined_six_detectors(self):
        process, out, counts, subtypes = self.run_fixture(
            ["teencode", "abbreviation", "missing_diacritics", "keyboard", "elongation", "obfuscation"], text="không đẹp")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(len(out), 15)
        self.assertEqual(counts.unique_positions.sum(), 9)
        self.assertEqual(set(out.phenomenon), {"teencode", "abbreviation", "missing_diacritics", "keyboard_error", "elongation", "obfuscation"})
        self.assertEqual(set(out.eligibility_status), {"candidate"})
        self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        self.assertEqual(subtypes[subtypes.phenomenon == "obfuscation"].unique_positions.tolist(), [2, 2, 2])

    def test_runner_empty_special_fixture(self):
        process, out, counts, subtypes = self.run_fixture(["obfuscation"], text="@đẹp <URL>")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertTrue(out.empty)
        self.assertTrue(counts.empty)
        self.assertTrue(subtypes.empty)

    def test_runner_rejects_duplicates_and_lexical_config_misuse(self):
        for detectors, configs in [(["obfuscation", "obfuscation"], None),
                                   (["obfuscation"], [str(DEFAULT_LEET_CONFIG)]),
                                   (["teencode", "obfuscation"], [str(DEFAULT_LEET_CONFIG)])]:
            with self.subTest(detectors=detectors):
                process, out, counts, subtypes = self.run_fixture(detectors, configs=configs)
                self.assertNotEqual(process.returncode, 0)
                self.assertIsNone(out)


class ObfuscationTargetConfigTests(unittest.TestCase):
    def setUp(self):
        self.config = yaml.safe_load(DEFAULT_TARGET_CONFIG.read_text(encoding="utf-8"))

    def load_fixture(self, config):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "targets.yaml"
            path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
            return load_obfuscation_target_config(path)

    def test_reviewed_v2_target_set_and_immutability(self):
        loaded = load_obfuscation_target_config()
        self.assertEqual(loaded.version, "v2")
        self.assertEqual(len(loaded.approved_targets), 18)
        self.assertIn("chó", loaded.approved_targets)
        self.assertIn("ngu", loaded.approved_targets)
        self.assertNotIn("thì", loaded.approved_targets)
        self.assertIsInstance(loaded.approved_targets, frozenset)

    def test_rejects_unsupported_structure_and_matching_policy(self):
        mutations = (
            {"version": "v1"}, {"status": "frozen"}, {"phenomenon": "Teencode"},
            {"unknown": "extra"}, {"target_matching": {"match_type": "substring"}},
            {"target_matching": self.config["target_matching"] | {"case_sensitive": True}},
            {"target_matching": self.config["target_matching"] | {"unicode_normalization": "NFD"}},
            {"target_matching": self.config["target_matching"] | {"match_type": "fuzzy"}},
            {"approved_targets": []}, {"approved_targets": "ngu"},
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.load_fixture(self.config | mutation)

    def test_rejects_empty_nonlexical_and_normalized_duplicate_targets(self):
        for targets in ([""], [None], [123], [" "], ["ngu chó"], ["ngu!"],
                        ["ngu2"], ["_ngu"], ["x"], ["🙂"], ["chó", "CHÓ"]):
            with self.subTest(targets=targets), self.assertRaises(ValueError):
                self.load_fixture(self.config | {"approved_targets": targets})

    def test_nfd_target_normalized_and_duplicate_yaml_key_rejected(self):
        loaded = self.load_fixture(self.config | {
            "approved_targets": [unicodedata.normalize("NFD", "CHÓ")],
        })
        self.assertEqual(loaded.approved_targets, frozenset({"chó"}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "targets.yaml"
            path.write_text(DEFAULT_TARGET_CONFIG.read_text(encoding="utf-8")
                            + '\nversion: "v3"\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate YAML key"):
                load_obfuscation_target_config(path)


class ObfuscationV2DetectorTests(unittest.TestCase):
    @staticmethod
    def frame(text):
        return pd.DataFrame([{"source_id": "synthetic-1", "canonical_draft": text, "label": 0}])

    def detect(self, text):
        return detect_obfuscation_candidates(self.frame(text), mode="v2")

    def test_exact_token_accent_and_case_boundaries(self):
        out = self.detect("thì ngu ngủ CHÓ chuyện chửi")
        self.assertEqual(set(out.canonical_unit), {"ngu", "CHÓ", "chửi"})
        self.assertFalse({"thì", "ngủ", "chuyện"} & set(out.canonical_unit))
        self.assertEqual(set(out.eligibility_status), {"candidate"})
        self.assertEqual(set(out.config_version), {"v2"})
        self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        for row in out.itertuples():
            self.assertEqual(row.canonical_text[row.start_char:row.end_char], row.canonical_unit)
        self.assertTrue(self.detect("thì ngủ chuyện").empty)

    def test_no_substring_or_special_token_fragment_matching(self):
        out = self.detect("nguyen choáng chó2 _chó @chó #chó https://x.vn/chó chó")
        self.assertEqual(set(out.canonical_unit), {"chó"})
        self.assertEqual(set(out.start_char), {len("nguyen choáng chó2 _chó @chó #chó https://x.vn/chó ")})

    def test_multiple_occurrences_surface_offsets_and_nfc(self):
        text = "🙂 CHÓ, chó! CHÓ"
        out = self.detect(text)
        self.assertEqual(list(out.drop_duplicates("position_id").canonical_unit), ["CHÓ", "chó", "CHÓ"])
        self.assertEqual(list(zip(out.start_char.unique(), out.end_char.unique())), [(2, 5), (7, 10), (12, 15)])
        self.assertEqual(out.position_id.nunique(), 3)
        self.assertEqual(len(out), 9)
        pd.testing.assert_frame_equal(out, self.detect(unicodedata.normalize("NFD", text)))
        for row in out.itertuples():
            self.assertEqual(text[row.start_char:row.end_char], row.canonical_unit)
        sep = out[(out.canonical_unit == "CHÓ") & (out.subtype == "OBF_SEP")].iloc[0]
        self.assertEqual(json.loads(sep.candidate_variants)[0], "C.H.Ó")

    def test_three_subtypes_independent_and_candidate_only(self):
        out = self.detect("chó")
        self.assertEqual(out.subtype.tolist(), ["OBF_SEP", "OBF_SUB_LEET", "OBF_MASK"])
        self.assertEqual(out.position_id.nunique(), 1)
        variants = {row.subtype: json.loads(row.candidate_variants) for row in out.itertuples()}
        self.assertEqual(variants["OBF_SEP"], ["c.h.ó", "c-h-ó", "c_h_ó"])
        self.assertEqual(variants["OBF_SUB_LEET"], ["ch0"])
        self.assertEqual(variants["OBF_MASK"], ["*hó", "c*ó", "ch*"])
        self.assertEqual(set(out.eligibility_status), {"candidate"})

    def test_v1_default_and_explicit_mode_regression(self):
        frame = self.frame("thì chó")
        default = detect_obfuscation_candidates(frame)
        explicit_v1 = detect_obfuscation_candidates(frame, mode="v1")
        pd.testing.assert_frame_equal(default, explicit_v1)
        self.assertIn("thì", set(default.canonical_unit))
        self.assertNotIn("thì", set(detect_obfuscation_candidates(frame, mode="v2").canonical_unit))
        with self.assertRaises(ValueError):
            detect_obfuscation_candidates(frame, mode="v3")
        with self.assertRaises(ValueError):
            detect_obfuscation_candidates(frame, target_config_path=DEFAULT_TARGET_CONFIG)

    def test_custom_v2_config_and_deterministic_output(self):
        frame = pd.concat([self.frame("chó ngu chó"), self.frame("ngu CHÓ").assign(source_id="synthetic-2")])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "targets.yaml"
            config = yaml.safe_load(DEFAULT_TARGET_CONFIG.read_text(encoding="utf-8"))
            config["approved_targets"] = ["ngu"]
            path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
            out = detect_obfuscation_candidates(frame, mode="v2", target_config_path=path)
        self.assertEqual(set(out.canonical_unit), {"ngu"})
        self.assertEqual(out.position_id.nunique(), 2)
        pd.testing.assert_frame_equal(self.detect("chó ngu chó"), self.detect("chó ngu chó"))
        pd.testing.assert_frame_equal(
            detect_obfuscation_candidates(frame, mode="v2"),
            detect_obfuscation_candidates(frame, mode="v2"),
        )


if __name__ == "__main__":
    unittest.main()
