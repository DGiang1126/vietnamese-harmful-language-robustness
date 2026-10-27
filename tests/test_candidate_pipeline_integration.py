"""Historical TC/ABB-v2 + EL20 seven-detector regression on 12 synthetic rows.

Fixture labels are test inputs, not human-reviewed semantic annotations.
These tests exercise composition/lineage, not model performance or eligibility.
"""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata
import unittest

import pandas as pd

from src.eligibility.candidate_utils import (
    CANDIDATE_COLUMNS, excluded_special_token_spans, token_spans,
)
from src.eligibility.mapping_detector import detect_mapping_candidates, load_mapping_rules
from src.eligibility.missing_diacritics_detector import detect_missing_diacritics_candidates
from src.eligibility.keyboard_detector import detect_keyboard_candidates
from src.eligibility.elongation_detector import detect_elongation_candidates
from src.eligibility.obfuscation_detector import (
    detect_obfuscation_candidates, load_obfuscation_target_config,
)
from src.eligibility.spacing_detector import detect_spacing_candidates


ROOT = Path(__file__).resolve().parents[1]
HISTORICAL_LEXICAL = ROOT / "tests/fixtures/tc_abb_wave2"
HISTORICAL_EL = ROOT / "tests/fixtures/elongation_targets_v1.yaml"
FIXTURE = ROOT / "tests/fixtures/candidate_pipeline_integration.csv"
DETECTORS = ["teencode", "abbreviation", "missing_diacritics", "keyboard",
             "elongation", "obfuscation", "spacing"]
PHENOMENA = {"teencode", "abbreviation", "missing_diacritics", "keyboard_error",
             "elongation", "obfuscation", "spacing_manipulation"}
RECORD_KEY = ["position_id", "subtype", "rule_id"]
SCHEMA = [
    "source_id", "canonical_text", "label", "phenomenon", "subtype", "position_id",
    "start_char", "end_char", "canonical_unit", "candidate_variants",
    "num_candidate_variants", "rule_id", "eligibility_status", "reason_code",
    "review_note", "config_version",
]


def resource_hashes():
    """Frozen YAMLs and real review workbooks; ignore Excel temporary lock files."""
    paths = list((ROOT / "configs/perturbations").glob("*.yaml"))
    paths += [p for p in (ROOT / "data/interim").glob("*.xlsx") if not p.name.startswith("~$")]
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def run_cli(source, directory, detectors=DETECTORS):
    directory.mkdir()
    paths = {name: directory / f"{name}.csv" for name in ("candidates", "counts", "subtypes")}
    command = [sys.executable, str(ROOT / "scripts/05_run_eligibility.py"),
               "--input", str(source), "--output", str(paths["candidates"]),
               "--counts-output", str(paths["counts"]),
               "--subtype-counts-output", str(paths["subtypes"]), "--detectors", *detectors,
               "--configs", str(HISTORICAL_LEXICAL/"teencode_v2.yaml"), str(HISTORICAL_LEXICAL/"abbreviation_v2.yaml"),
               "--elongation-config", str(HISTORICAL_EL)]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if result.returncode:
        raise AssertionError(result.stderr)
    frames = {name: pd.read_csv(path, keep_default_na=False, dtype={"source_id": str})
              for name, path in paths.items()}
    return result, paths, frames


class CandidatePipelineIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before_hashes = resource_hashes()
        cls.frame = pd.read_csv(FIXTURE, dtype={"source_id": str})
        cls.original = cls.frame.copy(deep=True)
        teen = load_mapping_rules(HISTORICAL_LEXICAL / "teencode_v2.yaml")
        abbr = load_mapping_rules(HISTORICAL_LEXICAL / "abbreviation_v2.yaml")
        cls.calls = {
            "teencode": lambda df: detect_mapping_candidates(df, teen),
            "abbreviation": lambda df: detect_mapping_candidates(df, abbr),
            "missing_diacritics": detect_missing_diacritics_candidates,
            "keyboard": detect_keyboard_candidates,
            "elongation": lambda df: detect_elongation_candidates(df, config_path=HISTORICAL_EL),
            "obfuscation": detect_obfuscation_candidates,
            "spacing": detect_spacing_candidates,
        }
        cls.outputs = {name: call(cls.frame) for name, call in cls.calls.items()}
        cls.expected = pd.concat([detect_mapping_candidates(cls.frame, teen + abbr)]
                                 + [cls.outputs[name] for name in DETECTORS[2:]], ignore_index=True)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.run_a = run_cli(FIXTURE, Path(cls.tmp.name) / "run-a")
        cls.run_b = run_cli(FIXTURE, Path(cls.tmp.name) / "run-b")
        cls.combined = cls.run_a[2]["candidates"]

    def test_controlled_fixture_exercises_every_family(self):
        self.assertEqual(len(self.frame), 12)
        self.assertEqual(self.frame.source_id.tolist(), [f"{i:04d}" for i in range(1, 13)])
        self.assertEqual(set(self.combined.phenomenon), PHENOMENA)
        expected_subtypes = {"keyboard_error": {"KEY_DUP", "KEY_IME"},
                             "obfuscation": {"OBF_SEP", "OBF_SUB_LEET", "OBF_MASK"},
                             "spacing_manipulation": {"SPLIT", "MERGE"}}
        for phenomenon, expected in expected_subtypes.items():
            self.assertEqual(set(self.combined.loc[self.combined.phenomenon == phenomenon, "subtype"]), expected)
        self.assertEqual(set(self.frame.label), {0, 1, 2})

    def test_every_detector_and_combined_output_exact_schema_candidate_only(self):
        self.assertEqual(CANDIDATE_COLUMNS, SCHEMA)
        for name, out in {**self.outputs, "combined": self.combined}.items():
            with self.subTest(detector=name):
                self.assertEqual(list(out.columns), SCHEMA)
                self.assertEqual(set(out.eligibility_status), {"candidate"})

    def test_cli_matches_direct_composition_without_lost_or_added_records(self):
        pd.testing.assert_frame_equal(self.expected, self.combined, check_dtype=False)
        concatenated = pd.concat(list(self.outputs.values()), ignore_index=True)
        pd.testing.assert_frame_equal(
            concatenated.sort_values(RECORD_KEY).reset_index(drop=True),
            self.combined.sort_values(RECORD_KEY).reset_index(drop=True), check_dtype=False,
        )

    def test_multi_phenomenon_same_sentence_and_span_preserved(self):
        sentence = self.combined[self.combined.source_id == "0001"]
        self.assertEqual(set(sentence.phenomenon), PHENOMENA)
        shared_span = sentence[sentence.canonical_unit == "không"]
        self.assertEqual(set(shared_span.phenomenon),
                         {"teencode", "abbreviation", "missing_diacritics", "keyboard_error", "obfuscation"})
        ids = shared_span.groupby("phenomenon").position_id.apply(set).tolist()
        self.assertEqual(len(set.union(*ids)), len(ids))

    def test_position_identity_bijection_and_unique_record_keys(self):
        by_identity, by_id = defaultdict(set), defaultdict(set)
        for r in self.combined.itertuples():
            identity = (r.source_id, r.phenomenon, r.start_char, r.end_char)
            by_identity[identity].add(r.position_id)
            by_id[r.position_id].add(identity)
        self.assertTrue(all(len(ids) == 1 for ids in by_identity.values()))
        self.assertTrue(all(len(identities) == 1 for identities in by_id.values()))
        self.assertFalse(self.combined.duplicated(RECORD_KEY).any())

    def test_subtype_sharing_and_repeated_occurrences(self):
        out = self.combined[self.combined.source_id == "0003"]
        for phenomenon, unit, subtypes in (
            ("keyboard_error", "đẹp", {"KEY_DUP", "KEY_IME"}),
            ("obfuscation", "đẹp", {"OBF_SEP", "OBF_SUB_LEET", "OBF_MASK"}),
        ):
            records = out[(out.phenomenon == phenomenon) & (out.canonical_unit == unit)]
            self.assertEqual(records.position_id.nunique(), 2)
            self.assertEqual(len(records), 2 * len(subtypes))
            for _, occurrence in records.groupby(["start_char", "end_char"]):
                self.assertEqual(set(occurrence.subtype), subtypes)
                self.assertEqual(occurrence.position_id.nunique(), 1)
        for subtype, unit in (("SPLIT", "ngu"), ("MERGE", "chia tay")):
            records = out[(out.phenomenon == "spacing_manipulation") & (out.subtype == subtype)]
            self.assertEqual(records.canonical_unit.tolist(), [unit, unit])
            self.assertEqual(records.position_id.nunique(), 2)

    def test_identical_text_different_source_ids_never_collide(self):
        a = self.combined[self.combined.source_id == "0001"]
        b = self.combined[self.combined.source_id == "0002"]
        self.assertEqual(len(a), len(b))
        self.assertFalse(set(a.position_id) & set(b.position_id))
        pd.testing.assert_frame_equal(a.drop(columns=["source_id", "label", "position_id"]).reset_index(drop=True),
                                      b.drop(columns=["source_id", "label", "position_id"]).reset_index(drop=True))

    def test_all_offsets_nfc_text_and_labels_trace_to_input(self):
        sources = self.frame.set_index("source_id")
        for r in self.combined.itertuples():
            text = unicodedata.normalize("NFC", sources.loc[r.source_id, "canonical_draft"])
            self.assertEqual(r.canonical_text, text)
            self.assertEqual(r.label, sources.loc[r.source_id, "label"])
            self.assertEqual(text[r.start_char:r.end_char], r.canonical_unit)
            self.assertTrue(0 <= r.start_char < r.end_char <= len(text))
            self.assertFalse(unicodedata.category(text[r.start_char]).startswith("M"))
            if r.end_char < len(text):
                self.assertFalse(unicodedata.category(text[r.end_char]).startswith("M"))
            span_detector = (r.phenomenon == "abbreviation" and r.canonical_unit == "mọi người"
                             or r.phenomenon == "spacing_manipulation" and r.subtype == "MERGE")
            if span_detector:
                self.assertIn(" ".join(r.canonical_unit.casefold().split()),
                              {"mọi người", "1 tháng", "chia tay", "con chó"})
            else:
                self.assertIn((r.start_char, r.end_char), list(token_spans(text)))

    def test_nfc_nfd_equivalent_across_all_detectors(self):
        source = self.frame.set_index("source_id")
        self.assertNotEqual(source.loc["0005", "canonical_draft"],
                            unicodedata.normalize("NFC", source.loc["0005", "canonical_draft"]))
        a = self.combined[self.combined.source_id == "0004"]
        b = self.combined[self.combined.source_id == "0005"]
        pd.testing.assert_frame_equal(a.drop(columns=["source_id", "position_id"]).reset_index(drop=True),
                                      b.drop(columns=["source_id", "position_id"]).reset_index(drop=True))
        for name, call in self.calls.items():
            nfd_row = self.frame[self.frame.source_id == "0005"].copy()
            nfc_row = nfd_row.copy()
            nfc_row["canonical_draft"] = nfc_row.canonical_draft.map(lambda s: unicodedata.normalize("NFC", s))
            with self.subTest(detector=name):
                pd.testing.assert_frame_equal(call(nfd_row), call(nfc_row))

    def test_variants_json_lengths_unique_alternatives_for_every_record(self):
        for r in self.combined.itertuples():
            variants = json.loads(r.candidate_variants)
            self.assertIsInstance(variants, list)
            self.assertTrue(variants)
            self.assertTrue(all(isinstance(v, str) and v.strip() for v in variants))
            self.assertEqual(r.num_candidate_variants, len(variants))
            self.assertEqual(len(variants), len(set(variants)))

    def test_phenomenon_and_subtype_summaries_reconcile_independently(self):
        out = self.combined
        for name, groups in (("counts", ["phenomenon", "label"]),
                             ("subtypes", ["phenomenon", "subtype", "label"])):
            summary = self.run_a[2][name]
            self.assertFalse(summary.duplicated(groups).any())
            self.assertEqual(set(map(tuple, summary[groups].itertuples(index=False, name=None))),
                             set(map(tuple, out[groups].drop_duplicates().itertuples(index=False, name=None))))
            for r in summary.itertuples():
                records = out
                for key in groups:
                    records = records[records[key] == getattr(r, key)]
                self.assertEqual(r.candidate_records, len(records))
                self.assertEqual(r.candidate_variants, sum(len(json.loads(v)) for v in records.candidate_variants))
                self.assertEqual(r.unique_positions, len(set(records.position_id)))
                self.assertEqual(r.unique_sources, len(set(records.source_id)))
            self.assertEqual(summary.candidate_records.sum(), len(out))
            self.assertEqual(summary.candidate_variants.sum(), out.num_candidate_variants.sum())
        counts, subtypes = self.run_a[2]["counts"], self.run_a[2]["subtypes"]
        self.assertEqual(counts.unique_positions.sum(), out.position_id.nunique())
        for phenomenon in ("keyboard_error", "obfuscation"):
            self.assertGreater(subtypes[subtypes.phenomenon == phenomenon].unique_positions.sum(),
                               counts[counts.phenomenon == phenomenon].unique_positions.sum())
        spacing = out[out.phenomenon == "spacing_manipulation"]
        self.assertGreater(spacing.num_candidate_variants.sum(), spacing.position_id.nunique())

    def test_console_has_records_variants_positions_and_sources(self):
        out = self.combined
        for line in (f"Input rows: {len(self.frame)}", f"Candidate records: {len(out)}",
                     f"Candidate variants: {out.num_candidate_variants.sum()}",
                     f"Unique candidate positions: {out.position_id.nunique()}",
                     f"Unique candidate sources: {out.source_id.nunique()}"):
            self.assertIn(line, self.run_a[0].stdout)

    def test_shared_special_token_policy_applies_to_every_output_and_partial_span(self):
        special = self.frame.loc[self.frame.source_id == "0006", "canonical_draft"].iloc[0]
        self.assertEqual([special[a:b] for a, b in excluded_special_token_spans(special)],
                         ["https://x.vn/không", "http://x.vn/đẹp", "www.x.vn/ngu", "@không", "#đẹp",
                          "@ngu", "#chó", "<URL>", "<USER>", "< url >", "< user >"])
        for name, out in {**self.outputs, "combined": self.combined}.items():
            with self.subTest(detector=name):
                self.assertTrue(out[out.source_id == "0006"].empty)
                for r in out.itertuples():
                    self.assertFalse(any(r.start_char < b and a < r.end_char
                                         for a, b in excluded_special_token_spans(r.canonical_text)))
        mixed = self.combined[self.combined.source_id == "0007"]
        text = self.frame.loc[self.frame.source_id == "0007", "canonical_draft"].iloc[0]
        for phenomenon, subtype, unit in (("abbreviation", "", "mọi người"),
                                         ("spacing_manipulation", "MERGE", "chia tay"),
                                         ("spacing_manipulation", "SPLIT", "chó"),
                                         ("spacing_manipulation", "SPLIT", "ngu")):
            occurrence = mixed[(mixed.phenomenon == phenomenon) & (mixed.subtype == subtype)
                               & (mixed.canonical_unit == unit)]
            self.assertEqual(occurrence.start_char.tolist(), [text.rfind(unit)])

    def test_empty_missing_whitespace_rows_safe_in_combined_run(self):
        self.assertTrue(pd.isna(self.frame.loc[self.frame.source_id == "0008", "canonical_draft"].iloc[0]))
        for out in [*self.outputs.values(), self.combined]:
            self.assertFalse(out.source_id.isin(["0008", "0009"]).any())
        subset = self.frame[self.frame.source_id.isin(["0006", "0008", "0009"])]
        path = Path(self.tmp.name) / "empty-fixture.csv"
        subset.to_csv(path, index=False)
        process, paths, frames = run_cli(path, Path(self.tmp.name) / "empty-run")
        self.assertTrue(all(frame.empty for frame in frames.values()))
        self.assertEqual(list(frames["candidates"].columns), SCHEMA)
        for summary in (frames["counts"], frames["subtypes"]):
            self.assertTrue({"unique_sources", "unique_positions", "candidate_records", "candidate_variants"}
                            <= set(summary.columns))
        self.assertIn("Unique candidate sources: 0", process.stdout)

    def test_two_runs_byte_identical_order_ids_variants_offsets_summaries(self):
        for name in ("candidates", "counts", "subtypes"):
            self.assertEqual(self.run_a[1][name].read_bytes(), self.run_b[1][name].read_bytes())
            pd.testing.assert_frame_equal(self.run_a[2][name], self.run_b[2][name])
        def summary_stdout(process):
            return "\n".join(line for line in process.stdout.splitlines() if not line.startswith(
                ("Saved ", "Elongation candidate provenance: ", "TC/ABB candidate provenance: ")))
        self.assertEqual(summary_stdout(self.run_a[0]), summary_stdout(self.run_b[0]))

    def test_no_detector_state_leakage_or_input_mutation(self):
        for name in reversed(DETECTORS):
            pd.testing.assert_frame_equal(self.calls[name](self.frame), self.outputs[name])
        pd.testing.assert_frame_equal(self.frame, self.original)

    def test_cli_detector_argument_order_does_not_change_results(self):
        _, paths, frames = run_cli(FIXTURE, Path(self.tmp.name) / "reverse-selection", list(reversed(DETECTORS)))
        for name, path in paths.items():
            self.assertEqual(path.read_bytes(), self.run_a[1][name].read_bytes())

    def test_known_taxonomy_examples_survive_composition(self):
        out = self.combined[self.combined.source_id == "0001"]
        families = {(r.canonical_unit, r.phenomenon, r.subtype): json.loads(r.candidate_variants)
                    for r in out.itertuples()}
        expected = {
            ("không", "teencode", ""): "khum", ("không", "abbreviation", ""): "ko",
            ("không", "missing_diacritics", ""): "khong", ("không", "keyboard_error", "KEY_IME"): "khoong",
            ("đẹp", "keyboard_error", "KEY_DUP"): "đẹpp", ("đẹp", "elongation", ""): "đẹpppp",
            ("không", "obfuscation", "OBF_SUB_LEET"): "kh0ng", ("ngu", "obfuscation", "OBF_SEP"): "n.g.u",
            ("ngu", "spacing_manipulation", "SPLIT"): "ng u", ("chia tay", "spacing_manipulation", "MERGE"): "chiatay",
        }
        for key, variant in expected.items():
            self.assertIn(variant, families[key])
            self.assertEqual([other for other, variants in families.items()
                              if other[0] == key[0] and variant in variants], [key])

    def test_rule_ids_and_config_provenance_remain_current(self):
        expected = {
            ("teencode", ""): ("TEENCODE_", "v2"),
            ("abbreviation", ""): ("ABBREVIATION_", "v2"),
            ("missing_diacritics", ""): ("MD_STRIP_TOKEN", "rules/missing_diacritics/v1"),
            ("keyboard_error", "KEY_DUP"): ("KEY_DUP_FINAL_ONCE", "rules/keyboard_error/v1"),
            ("keyboard_error", "KEY_IME"): ("KEY_IME_TELEX_CANONICAL_RAW", "rules/keyboard_error/v1"),
            ("elongation", ""): ("ELONG_FINAL_PLUS3", "v1"),
            ("obfuscation", "OBF_SEP"): ("OBF_SEP_ALL_INTERNAL", "rules/obfuscation/v1"),
            ("obfuscation", "OBF_SUB_LEET"): ("OBF_SUB_LEET_SINGLE_GRAPHEME", "v1"),
            ("obfuscation", "OBF_MASK"): ("OBF_MASK_ASTERISK", "rules/obfuscation/v1"),
            ("spacing_manipulation", "SPLIT"): ("SPC_SPLIT_TOKEN", "v1"),
            ("spacing_manipulation", "MERGE"): ("SPC_MERGE_SPAN", "v1"),
        }
        for r in self.combined.itertuples():
            rule_id, version = expected[(r.phenomenon, r.subtype)]
            self.assertEqual(r.config_version, version)
            if r.phenomenon in ("teencode", "abbreviation"):
                self.assertTrue(r.rule_id.startswith(rule_id))
            else:
                self.assertEqual(r.rule_id, rule_id)

    def test_frozen_config_and_workbook_hashes_unchanged(self):
        self.assertIn("configs/perturbations/obfuscation_substitution.yaml", self.before_hashes)
        self.assertIn("configs/perturbations/obfuscation_targets_v2.yaml", self.before_hashes)
        self.assertEqual(resource_hashes(), self.before_hashes)

    def test_explicit_v2_obfuscation_composes_with_common_candidate_schema(self):
        v1 = self.outputs["obfuscation"]
        v2 = detect_obfuscation_candidates(self.frame, mode="v2")
        approved = load_obfuscation_target_config().approved_targets
        self.assertFalse(v2.empty)
        self.assertEqual(list(v2.columns), CANDIDATE_COLUMNS)
        self.assertTrue(set(v2.position_id).issubset(set(v1.position_id)))
        self.assertTrue(all(r.canonical_unit.casefold() in approved for r in v2.itertuples()))
        self.assertNotIn("đẹp", set(v2.canonical_unit))
        self.assertEqual(set(v2.eligibility_status), {"candidate"})
        self.assertEqual(set(v2.config_version), {"v2"})
        combined = pd.concat([self.outputs[name] for name in DETECTORS if name != "obfuscation"]
                             + [v2], ignore_index=True)
        self.assertEqual(list(combined.columns), CANDIDATE_COLUMNS)
        self.assertFalse(combined.duplicated(RECORD_KEY).any())


if __name__ == "__main__":
    unittest.main()
