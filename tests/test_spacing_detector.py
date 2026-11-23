"""Spacing v1 transformations, Stage A matching and seven-detector regression.

Alternate configs and CLI data are temporary synthetic fixtures only.
"""
from contextlib import contextmanager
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

from src.eligibility.candidate_utils import CANDIDATE_COLUMNS, is_grapheme_boundary
from src.eligibility.spacing_detector import (
    DEFAULT_SPLIT_CONFIG, DEFAULT_MERGE_CONFIG, detect_spacing_candidates,
    load_spacing_configs,
)
from src.eligibility.mapping_detector import (
    build_candidate_counts, detect_mapping_candidates, load_mapping_rules,
)
from src.eligibility.missing_diacritics_detector import detect_missing_diacritics_candidates
from src.eligibility.keyboard_detector import detect_keyboard_candidates
from src.eligibility.elongation_detector import detect_elongation_candidates
from src.eligibility.obfuscation_detector import detect_obfuscation_candidates
from src.perturbations.spacing import merge_span, split_token_variants


ROOT = Path(__file__).resolve().parents[1]
ALL_DETECTORS = ["teencode", "abbreviation", "missing_diacritics", "keyboard",
                 "elongation", "obfuscation", "spacing"]


@contextmanager
def synthetic_configs(*, split_update=None, merge_update=None):
    split = yaml.safe_load(DEFAULT_SPLIT_CONFIG.read_text(encoding="utf-8"))
    merge = yaml.safe_load(DEFAULT_MERGE_CONFIG.read_text(encoding="utf-8"))
    split.update(split_update or {})
    merge.update(merge_update or {})
    with tempfile.TemporaryDirectory() as tmp:
        paths = [Path(tmp) / "split.yaml", Path(tmp) / "merge.yaml"]
        for path, config in zip(paths, (split, merge)):
            path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
        yield paths


class SpacingLoaderTests(unittest.TestCase):
    def test_frozen_lists_loaded_from_both_dedicated_configs(self):
        config = load_spacing_configs()
        self.assertEqual(config.split_targets, ("chó", "xác", "ngu"))
        self.assertEqual(config.merge_spans, (("1", "tháng"), ("chia", "tay"), ("con", "chó")))
        self.assertEqual((config.split_version, config.merge_version), ("v1", "v1"))

    def test_both_headers_validated(self):
        for subtype in ("split", "merge"):
            for key, value in (("version", "v2"), ("status", "draft"),
                               ("phenomenon", "Obfuscation"), ("subtype", "split")):
                update = {f"{subtype}_update": {key: value}}
                with self.subTest(subtype=subtype, key=key), synthetic_configs(**update) as paths:
                    with self.assertRaises(ValueError):
                        load_spacing_configs(*paths)

    def test_missing_empty_or_non_list_units_rejected(self):
        for subtype, key in (("split", "targets"), ("merge", "spans")):
            for value in (None, [], "ngu", {"ngu": "ng u"}, [None], [3], [" "]):
                with self.subTest(subtype=subtype, value=value), synthetic_configs(
                    **{f"{subtype}_update": {key: value}}
                ) as paths:
                    with self.assertRaises(ValueError):
                        load_spacing_configs(*paths)

    def test_invalid_canonical_units_rejected(self):
        for target in ("n gu", "a", "ngu2", "chó!", "_ngu", "🙂ngu"):
            with self.subTest(target=target), synthetic_configs(split_update={"targets": [target]}) as paths:
                with self.assertRaises(ValueError):
                    load_spacing_configs(*paths)
        for span in ("chiatay", " chia tay", "chia tay ", "chia  tay", "chia\ttay", "chia, tay", "chia 🙂"):
            with self.subTest(span=span), synthetic_configs(merge_update={"spans": [span]}) as paths:
                with self.assertRaises(ValueError):
                    load_spacing_configs(*paths)

    def test_duplicate_units_under_nfc_casefold_rejected(self):
        for update in ({"split_update": {"targets": ["chó", unicodedata.normalize("NFD", "CHÓ")]}},
                       {"merge_update": {"spans": ["con chó", unicodedata.normalize("NFD", "CON CHÓ")]}}):
            with self.subTest(update=update), synthetic_configs(**update) as paths:
                with self.assertRaises(ValueError):
                    load_spacing_configs(*paths)

    def test_duplicate_yaml_keys_rejected_in_either_file(self):
        for i in (0, 1):
            with self.subTest(i=i), synthetic_configs() as paths:
                with paths[i].open("a", encoding="utf-8") as f:
                    f.write('\nversion: "v1"\n')
                with self.assertRaises(ValueError):
                    load_spacing_configs(*paths)

    def test_variant_mapping_resources_rejected(self):
        for subtype in ("split", "merge"):
            for key in ("mappings", "symbol_mappings", "variants", "observed_variant",
                        "spans" if subtype == "split" else "targets"):
                with self.subTest(subtype=subtype, key=key), synthetic_configs(
                    **{f"{subtype}_update": {key: []}}
                ) as paths:
                    with self.assertRaises(ValueError):
                        load_spacing_configs(*paths)

    def test_nfd_casefold_config_keys_and_no_workbook_runtime(self):
        with synthetic_configs(split_update={"targets": [unicodedata.normalize("NFD", "CHÓ")]},
                               merge_update={"spans": [unicodedata.normalize("NFD", "CON CHÓ")]}) as paths:
            with patch("pandas.read_excel", side_effect=AssertionError("No workbook runtime")):
                config = load_spacing_configs(*paths)
        self.assertEqual(config.split_targets, ("chó",))
        self.assertEqual(config.merge_spans, (("con", "chó"),))


class SpacingOperatorTests(unittest.TestCase):
    def test_split_all_three_target_alternatives(self):
        for token, expected in {"ngu": ["n gu", "ng u"], "xác": ["x ác", "xá c"],
                                "chó": ["c hó", "ch ó"]}.items():
            with self.subTest(token=token):
                self.assertEqual(split_token_variants(token), expected)

    def test_split_exactly_one_space_and_no_multi_space_evidence(self):
        for token in ("ngu", "xác", "chó"):
            variants = split_token_variants(token)
            self.assertEqual(len(variants), 2)
            for variant in variants:
                self.assertEqual(variant.count(" "), 1)
                self.assertEqual(variant.replace(" ", ""), token)
        self.assertNotIn("n g u", split_token_variants("ngu"))
        self.assertNotIn("x á c", split_token_variants("xác"))

    def test_split_preserves_case(self):
        self.assertEqual(split_token_variants("Ngu"), ["N gu", "Ng u"])
        self.assertEqual(split_token_variants("CHÓ"), ["C HÓ", "CH Ó"])

    def test_split_nfc_nfd_equivalence(self):
        for token in ("chó", "xác", "CHÓ"):
            self.assertEqual(split_token_variants(token), split_token_variants(unicodedata.normalize("NFD", token)))

    def test_split_residual_combining_mark_stays_attached(self):
        token = "x\u035các"
        self.assertEqual(split_token_variants(token), ["x\u035c ác", "x\u035cá c"])
        for variant in split_token_variants(token):
            boundary = variant.index(" ")
            self.assertFalse(unicodedata.category(variant[boundary + 1]).startswith("M"))

    def test_split_invalid_core_or_no_internal_boundary(self):
        for token in ("", "a", "ngu2", "n g u", "ngu!", "_ngu", "🙂", "\u035cngu"):
            with self.subTest(token=token):
                self.assertEqual(split_token_variants(token), [])

    def test_merge_all_three_spans_and_case(self):
        for span, expected in {"1 tháng": "1tháng", "chia tay": "chiatay", "con chó": "conchó",
                               "Chia TAY": "ChiaTAY", "CON CHÓ": "CONCHÓ"}.items():
            with self.subTest(span=span):
                self.assertEqual(merge_span(span), expected)

    def test_merge_only_removes_whitespace(self):
        for span in ("Chia\t \ntay", "1\u00a0tháng", "Con chó!", "chia, tay", "a b c"):
            with self.subTest(span=span):
                self.assertEqual(merge_span(span), "".join(c for c in span if not c.isspace()))

    def test_merge_nfc_nfd_equivalence_and_no_transform_input(self):
        self.assertEqual(merge_span(unicodedata.normalize("NFD", "Con chó")), "Conchó")
        for span in ("", "   ", "ngu", " chiatay", " chia tay", "chia tay "):
            with self.subTest(span=span):
                self.assertIsNone(merge_span(span))

    def test_operators_have_no_target_or_semantic_filter(self):
        self.assertEqual(split_token_variants("abcd"), ["a bcd", "ab cd", "abc d"])
        self.assertEqual(merge_span("tôi đi"), "tôiđi")


class SpacingDetectorTests(unittest.TestCase):
    @staticmethod
    def frame(text, sid="0001", label=0):
        return pd.DataFrame([{"source_id": sid, "canonical_draft": text, "label": label}])

    def detect(self, text, **kwargs):
        return detect_spacing_candidates(self.frame(text), **kwargs)

    @staticmethod
    def subtype(out, subtype):
        return out[out.subtype == subtype]

    def test_split_only_three_targets(self):
        out = self.detect("chó xác ngu không đẹp người tôi")
        self.assertEqual(out.canonical_unit.tolist(), ["chó", "xác", "ngu"])
        self.assertEqual(out.subtype.tolist(), ["SPLIT"] * 3)
        self.assertEqual([json.loads(v) for v in out.candidate_variants],
                         [["c hó", "ch ó"], ["x ác", "xá c"], ["n gu", "ng u"]])

    def test_split_whole_tokens_not_fragments_or_fuzzy(self):
        for text in ("người", "ngui", "chói", "xác2", "ngu2", "2ngu", "_chó", "chó_", "ngu\u035c"):
            with self.subTest(text=text):
                self.assertTrue(self.detect(text).empty)

    def test_split_case_preserved_with_casefold_lookup(self):
        out = self.detect("Ngu CHÓ Xác")
        self.assertEqual([json.loads(v) for v in out.candidate_variants],
                         [["N gu", "Ng u"], ["C HÓ", "CH Ó"], ["X ác", "Xá c"]])

    def test_split_repeated_occurrences_and_variant_counting(self):
        out = self.detect("ngu rồi ngu")
        self.assertEqual(len(out), 2)
        self.assertEqual(out.position_id.nunique(), 2)
        self.assertEqual(out.num_candidate_variants.tolist(), [2, 2])
        self.assertEqual(out.start_char.tolist(), [0, 8])
        self.assertEqual(build_candidate_counts(out).unique_positions.tolist(), [2])

    def test_split_attached_punctuation_offsets_and_replacement(self):
        text = '🙂 (Chó), "xác"; ngu!'
        out = self.detect(text)
        self.assertEqual(out.canonical_unit.tolist(), ["Chó", "xác", "ngu"])
        for r in out.itertuples():
            self.assertEqual(text[r.start_char:r.end_char], r.canonical_unit)
            for variant in json.loads(r.candidate_variants):
                perturbed = text[:r.start_char] + variant + text[r.end_char:]
                self.assertEqual(perturbed.replace(" ", ""), text.replace(" ", ""))
        self.assertIn('(Ch ó),', text[:out.iloc[0].start_char] + "Ch ó" + text[out.iloc[0].end_char:])

    def test_merge_only_three_approved_full_spans(self):
        out = self.subtype(self.detect("Sau 1 tháng chia tay, con chó vẫn ở đây."), "MERGE")
        self.assertEqual(out.canonical_unit.tolist(), ["1 tháng", "chia tay", "con chó"])
        self.assertEqual([json.loads(v) for v in out.candidate_variants], [["1tháng"], ["chiatay"], ["conchó"]])
        self.assertEqual(out.num_candidate_variants.tolist(), [1, 1, 1])

    def test_rejected_and_arbitrary_merge_absent(self):
        out = self.detect("mà tui tôi đi người hôm nay đi mọi người hôm nay đi học")
        self.assertTrue(out.empty)

    def test_merge_whole_span_boundaries(self):
        for text in ("xchia tay", "chia tayy", "chia_tay", "11 tháng", "1 tháng2", "con chó2",
                     "con_chó", "chiatay", "conchó", "1tháng"):
            with self.subTest(text=text):
                self.assertTrue(self.subtype(self.detect(text), "MERGE").empty)

    def test_merge_case_preserved_and_numeric_component(self):
        out = self.subtype(self.detect("1 THÁNG Chia TAY CON CHÓ"), "MERGE")
        self.assertEqual([json.loads(v)[0] for v in out.candidate_variants], ["1THÁNG", "ChiaTAY", "CONCHÓ"])

    def test_merge_does_not_cross_punctuation_emoji_or_invisible_char(self):
        for text in ("chia, tay", "chia-tay", "chia / tay", "chia 🙂 tay", "chia\u200btay",
                     "con; chó", "1. tháng", "chia❤️ tay"):
            with self.subTest(text=text):
                self.assertTrue(self.subtype(self.detect(text), "MERGE").empty)

    def test_merge_attached_punctuation_stays_outside_replacement(self):
        text = '(Chia tay), con chó!'
        out = self.subtype(self.detect(text), "MERGE")
        self.assertEqual(out.canonical_unit.tolist(), ["Chia tay", "con chó"])
        self.assertEqual(out.start_char.tolist(), [1, 12])
        self.assertEqual(out.end_char.tolist(), [9, 19])
        r = out.iloc[0]
        self.assertEqual(text[:r.start_char] + json.loads(r.candidate_variants)[0] + text[r.end_char:],
                         '(Chiatay), con chó!')

    def test_merge_repeated_occurrences_are_separate_positions(self):
        out = self.detect("chia tay rồi chia tay")
        self.assertEqual(len(out), 2)
        self.assertEqual(out.position_id.nunique(), 2)
        self.assertEqual(out.start_char.tolist(), [0, 13])
        self.assertEqual(out.canonical_unit.tolist(), ["chia tay", "chia tay"])

    def test_merge_whitespace_gaps_match_without_rewriting_text(self):
        text = "Chia\t \ntay 1\u00a0tháng"
        out = self.detect(text)
        self.assertEqual(out.canonical_text.tolist(), [text, text])
        self.assertEqual(out.canonical_unit.tolist(), ["Chia\t \ntay", "1\u00a0tháng"])
        self.assertEqual([json.loads(v) for v in out.candidate_variants], [["Chiatay"], ["1tháng"]])
        self.assertEqual(out.position_id.nunique(), 2)

    def test_nfc_nfd_identical_text_offsets_variants_ids(self):
        text = "🙂 xác, con chó 1 tháng Ngu!"
        a = self.detect(text)
        b = self.detect(unicodedata.normalize("NFD", text))
        pd.testing.assert_frame_equal(a, b)
        for r in b.itertuples():
            self.assertEqual(r.canonical_text[r.start_char:r.end_char], r.canonical_unit)
            self.assertTrue(is_grapheme_boundary(r.canonical_text, r.start_char))
            self.assertTrue(is_grapheme_boundary(r.canonical_text, r.end_char))

    def test_residual_marks_prevent_fragment_merge_match(self):
        for text in ("chia\u035c tay", "chia tay\u035c", "con chó\u035c"):
            with self.subTest(text=text):
                self.assertTrue(self.subtype(self.detect(text), "MERGE").empty)

    def test_split_global_url_mention_hashtag_exclusion(self):
        for text in ("@ngu", "#chó", "http://x/xác", "https://x/chó", "www.x.vn/ngu", "@Chó", "#NGU"):
            with self.subTest(text=text):
                self.assertTrue(self.detect(text).empty)
        out = self.detect("@ngu ngu #chó chó https://x/xác xác")
        self.assertEqual(out.canonical_unit.tolist(), ["ngu", "chó", "xác"])

    def test_merge_partial_special_token_overlap_excluded(self):
        for text in ("@chia tay", "chia #tay", "#chia tay", "con @chó", "https://x/chia tay",
                     "www.x.vn/con chó", "1 #tháng"):
            with self.subTest(text=text):
                self.assertTrue(self.subtype(self.detect(text), "MERGE").empty)
        out = self.subtype(self.detect("@chia tay; chia tay!"), "MERGE")
        self.assertEqual(out.start_char.tolist(), [11])

    def test_placeholders_use_shared_registry_even_partial_overlap(self):
        with synthetic_configs(split_update={"targets": ["url", "user", "ngu"]},
                               merge_update={"spans": ["url chó", "user ngu"]}) as paths:
            out = self.detect("<URL> chó < user > ngu URL chó user ngu",
                              split_config_path=paths[0], merge_config_path=paths[1])
        self.assertEqual(self.subtype(out, "MERGE").canonical_unit.tolist(), ["URL chó", "user ngu"])
        splits = self.subtype(out, "SPLIT")
        self.assertNotIn(1, splits.start_char.tolist())
        self.assertNotIn(12, splits.start_char.tolist())
        self.assertIn("ngu", splits.canonical_unit.tolist())
        for text in ("<URL>", "<USER>", "< url >", "<user>"):
            self.assertTrue(self.detect(text).empty)

    def test_candidate_schema_rule_ids_provenance_json_and_human_review(self):
        out = self.detect("con chó xác ngu 1 tháng chia tay")
        self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        self.assertEqual(set(out.phenomenon), {"spacing_manipulation"})
        self.assertEqual(set(out.subtype), {"SPLIT", "MERGE"})
        self.assertEqual(set(out.eligibility_status), {"candidate"})
        self.assertEqual(set(out.config_version), {"v1"})
        self.assertEqual(set(out.source_id), {"0001"})
        self.assertEqual(set(out.label), {0})
        for r in out.itertuples():
            self.assertEqual(r.rule_id, {"SPLIT": "SPC_SPLIT_TOKEN", "MERGE": "SPC_MERGE_SPAN"}[r.subtype])
            variants = json.loads(r.candidate_variants)
            self.assertEqual(r.num_candidate_variants, len(variants))
            self.assertEqual(len(variants), len(set(variants)))
            self.assertIn("human", r.review_note)

    def test_all_labels_same_proposals_no_semantic_filter(self):
        for label in (0, 1, 2, "CLEAN", "OFFENSIVE", "HATE"):
            with self.subTest(label=label):
                out = detect_spacing_candidates(self.frame("Thấy ngu chia tay", label=label))
                self.assertEqual(out.canonical_unit.tolist(), ["ngu", "chia tay"])
                self.assertEqual(out.label.tolist(), [label, label])

    def test_deterministic_ids_across_runs_and_source_order(self):
        frame = pd.concat([self.frame("ngu ngu", sid="a"), self.frame("chia tay", sid="b")])
        out = detect_spacing_candidates(frame)
        pd.testing.assert_frame_equal(out, detect_spacing_candidates(frame))
        self.assertEqual(set(out.position_id), set(detect_spacing_candidates(frame.iloc[::-1]).position_id))

    def test_config_drives_both_pools_without_mapping_loader_or_workbook(self):
        with synthetic_configs(split_update={"targets": ["abc"]}, merge_update={"spans": ["abc def"]}) as paths:
            with patch("pandas.read_excel", side_effect=AssertionError("No workbook runtime")), \
                    patch("src.eligibility.mapping_detector.load_mapping_rules", side_effect=AssertionError("Dedicated loader")):
                out = self.detect("ngu chia tay abc def", split_config_path=paths[0], merge_config_path=paths[1])
        self.assertEqual(out.canonical_unit.tolist(), ["abc", "abc def"])
        self.assertEqual(out.subtype.tolist(), ["SPLIT", "MERGE"])

    def test_future_overlapping_spans_retained_individually_no_combinations(self):
        with synthetic_configs(merge_update={"spans": ["a b", "b c", "a b c"]}) as paths:
            out = self.detect("a b c", split_config_path=paths[0], merge_config_path=paths[1])
        self.assertEqual(out.canonical_unit.tolist(), ["a b", "a b c", "b c"])
        self.assertEqual([json.loads(v) for v in out.candidate_variants], [["ab"], ["abc"], ["bc"]])
        self.assertEqual(out.position_id.nunique(), 3)
        self.assertEqual(out.num_candidate_variants.tolist(), [1, 1, 1])
        self.assertEqual(build_candidate_counts(out).unique_positions.tolist(), [3])

    def test_split_merge_overlap_does_not_drop_or_combine_positions(self):
        out = self.detect("con chó")
        self.assertEqual(out.canonical_unit.tolist(), ["con chó", "chó"])
        self.assertEqual(out.subtype.tolist(), ["MERGE", "SPLIT"])
        self.assertEqual(out.position_id.nunique(), 2)
        self.assertEqual(out.num_candidate_variants.sum(), 3)
        counts = build_candidate_counts(out, by_subtype=True)
        self.assertEqual(dict(zip(counts.subtype, counts.unique_positions)), {"MERGE": 1, "SPLIT": 1})

    def test_empty_missing_and_shared_input_validation(self):
        for text in ("", " ", None, float("nan"), pd.NA):
            with self.subTest(text=text):
                out = self.detect(text)
                self.assertTrue(out.empty)
                self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        self.assertTrue(detect_spacing_candidates(self.frame("").iloc[:0]).empty)
        for update in ({"source_id": ""}, {"label": 3}, {"canonical_draft": 42}):
            frame = self.frame("ngu")
            for key, value in update.items():
                frame[key] = value
            with self.subTest(update=update), self.assertRaises(ValueError):
                detect_spacing_candidates(frame)
        with self.assertRaises(ValueError):
            detect_spacing_candidates(pd.concat([self.frame("ngu")] * 2))

    def test_custom_column_names(self):
        frame = pd.DataFrame([{"id": "s", "text": "Ngu Chia tay", "gold": "HATE"}])
        out = detect_spacing_candidates(frame, source_id_col="id", text_col="text", label_col="gold")
        self.assertEqual(out.source_id.tolist(), ["s", "s"])
        self.assertEqual(out.label.tolist(), ["HATE", "HATE"])

    def test_cross_phenomenon_boundaries_all_seven(self):
        frame = self.frame("không đẹp ngu mọi người chia tay")
        rules = sum([load_mapping_rules(ROOT / "configs/perturbations" / f"{p}.yaml")
                     for p in ("teencode", "abbreviation")], [])
        out = pd.concat([detect_mapping_candidates(frame, rules), detect_missing_diacritics_candidates(frame),
                         detect_keyboard_candidates(frame), detect_elongation_candidates(frame),
                         detect_obfuscation_candidates(frame), detect_spacing_candidates(frame)])
        families = {(r.canonical_unit, r.phenomenon, r.subtype): json.loads(r.candidate_variants)
                    for r in out.itertuples()}
        for key, expected in {
            ("không", "teencode", ""): "khum", ("không", "abbreviation", ""): "ko",
            ("không", "missing_diacritics", ""): "khong", ("không", "keyboard_error", "KEY_IME"): "khoong",
            ("đẹp", "keyboard_error", "KEY_DUP"): "đẹpp", ("đẹp", "elongation", ""): "đẹpppp",
            ("ngu", "obfuscation", "OBF_SEP"): "n.g.u", ("ngu", "spacing_manipulation", "SPLIT"): "ng u",
            ("mọi người", "abbreviation", ""): "mn", ("chia tay", "spacing_manipulation", "MERGE"): "chiatay",
        }.items():
            self.assertIn(expected, families[key])
        for (unit, phenomenon, subtype), variants in families.items():
            if phenomenon == "spacing_manipulation":
                for v in variants:
                    self.assertEqual(v.replace(" ", ""), unit.replace(" ", ""))
            elif phenomenon == "obfuscation":
                self.assertFalse(any(c.isspace() for v in variants for c in v))


class SpacingRunnerTests(unittest.TestCase):
    def run_fixture(self, detectors, *, text="ngu chia tay", configs=None):
        with tempfile.TemporaryDirectory() as tmp:
            source, output, counts, subtypes = [Path(tmp) / name for name in ("in.csv", "out.csv", "counts.csv", "subtypes.csv")]
            SpacingDetectorTests.frame(text).to_csv(source, index=False)
            command = [sys.executable, str(ROOT / "scripts/05_run_eligibility.py"),
                       "--input", str(source), "--output", str(output), "--counts-output", str(counts),
                       "--subtype-counts-output", str(subtypes)]
            if detectors is not None:
                command += ["--detectors", *detectors]
            if configs:
                command += ["--configs", *configs]
            process = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            frames = [pd.read_csv(p, dtype={"source_id": str}) if p.exists() else None
                      for p in (output, counts, subtypes)]
            return process, *frames

    def test_runner_spacing_records_variants_positions_and_subtypes(self):
        process, out, counts, subtypes = self.run_fixture(["spacing"], text="chó xác ngu 1 tháng chia tay con chó")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(len(out), 7)
        self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        self.assertEqual(set(out.source_id), {"0001"})
        self.assertEqual(counts.unique_positions.tolist(), [7])
        self.assertEqual(counts.candidate_records.tolist(), [7])
        self.assertEqual(counts.candidate_variants.tolist(), [11])
        self.assertEqual(dict(zip(subtypes.subtype, subtypes.unique_positions)), {"MERGE": 3, "SPLIT": 4})
        self.assertEqual(dict(zip(subtypes.subtype, subtypes.candidate_variants)), {"MERGE": 3, "SPLIT": 8})
        for line in ("Candidate records: 7", "Candidate variants: 11", "Unique candidate positions: 7"):
            self.assertIn(line, process.stdout)

    def test_runner_all_seven_detectors(self):
        process, out, counts, subtypes = self.run_fixture(ALL_DETECTORS, text="không đẹp ngu chia tay")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(set(out.phenomenon), {"teencode", "abbreviation", "missing_diacritics", "keyboard_error",
                                             "elongation", "obfuscation", "spacing_manipulation"})
        self.assertEqual(set(out.eligibility_status), {"candidate"})
        self.assertEqual(counts.candidate_records.sum(), len(out))
        self.assertEqual(counts.candidate_variants.sum(), out.num_candidate_variants.sum())
        self.assertEqual(counts.unique_positions.sum(), out.position_id.nunique())
        spacing = subtypes[subtypes.phenomenon == "spacing_manipulation"]
        self.assertEqual(dict(zip(spacing.subtype, spacing.unique_positions)), {"MERGE": 1, "SPLIT": 1})

    def test_runner_empty_candidates_has_complete_count_headers(self):
        process, out, counts, subtypes = self.run_fixture(["spacing"], text="@ngu <URL> mà tui")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertTrue(out.empty)
        self.assertTrue(counts.empty)
        self.assertTrue(subtypes.empty)
        self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)
        self.assertEqual(list(counts.columns), ["phenomenon", "label", "unique_sources", "unique_positions",
                                               "candidate_records", "candidate_variants"])
        self.assertIn("Candidate variants: 0", process.stdout)

    def test_runner_rejects_duplicate_detectors_and_lexical_config_misuse(self):
        for detectors, configs in ((["spacing", "spacing"], None),
                                   (["spacing"], [str(DEFAULT_SPLIT_CONFIG)]),
                                   (["teencode", "spacing"], [str(DEFAULT_MERGE_CONFIG)])):
            with self.subTest(detectors=detectors):
                process, out, counts, subtypes = self.run_fixture(detectors, configs=configs)
                self.assertNotEqual(process.returncode, 0)
                self.assertIsNone(out)

    def test_runner_defaults_still_two_lexical_detectors(self):
        process, out, counts, subtypes = self.run_fixture(None, text="không ngu chia tay")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(set(out.phenomenon), {"teencode", "abbreviation"})


if __name__ == "__main__":
    unittest.main()
