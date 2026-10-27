import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata
import unittest

import pandas as pd

from src.eligibility.candidate_utils import CANDIDATE_COLUMNS, make_candidate_record
from src.eligibility.mapping_detector import (
    MappingRule, detect_mapping_candidates, load_mapping_rules,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "tests/fixtures/tc_abb_wave2"


class MappingHardeningTests(unittest.TestCase):
    def setUp(self):
        self.rules = sum((load_mapping_rules(CONFIG / f"{p}_v2.yaml")
                          for p in ("teencode", "abbreviation")), [])

    def detect(self, text, rules=None):
        return detect_mapping_candidates(pd.DataFrame([
            {"source_id": "s1", "canonical_draft": text, "label": 0}
        ]), self.rules if rules is None else rules)

    def test_exact_frozen_pairs(self):
        actual = {(r.phenomenon, r.canonical, v) for r in self.rules for v in r.variants}
        expected = {
            ("teencode", "không", v) for v in ("khum", "hong", "hok", "hem")
        } | {("teencode", c, v) for c, v in [("yêu", "iu"), ("vợ", "vk"), ("với", "vs")]} | {
            ("abbreviation", "không", v) for v in ("k", "ko", "kh")
        } | {("abbreviation", c, v) for c, v in [("được", "đc"), ("được", "dc"), ("mọi người", "mn")]}
        self.assertTrue(expected.issubset(actual))  # All 13 approved v1 carryovers survive.
        pins = {
            "teencode": (25, "924bd6f03338fc558f20223736e2dc684d89282edb6ab8180f05cb03ff2e70f8"),
            "abbreviation": (76, "100c847644794dadd9fec0a99bb88b6bd167225138c4dd8055e902c34c576a38"),
        }
        for ph, (count, digest) in pins.items():
            self.assertEqual(sum(p[0] == ph for p in actual), count)
            self.assertEqual(hashlib.sha256((CONFIG / f"{ph}_v2.yaml").read_bytes()).hexdigest(), digest)
        self.assertEqual(len(actual), 101)
        self.assertTrue(all(r.config_version == "v2" and r.config_status == "frozen" for r in self.rules))

    def test_no_unfrozen_pair_generated(self):
        self.assertTrue(self.detect("synthetic_unmapped_unit").empty)
        self.assertNotIn("khong", [v for row in self.detect("không").itertuples()
                                    for v in json.loads(row.candidate_variants)])
        self.assertEqual(json.loads(self.detect("vô zô").iloc[0].candidate_variants), ["dô", "zô"])

    def test_boundaries_and_punctuation(self):
        out = self.detect("khôngg xkhông không2 _không (không),không!")
        self.assertEqual(len(out), 4)
        self.assertTrue(all(out.canonical_unit == "không"))

    def test_occurrences_variants_and_cross_phenomenon(self):
        out = self.detect("không không")
        self.assertEqual(len(out), 4)
        self.assertEqual(out.position_id.nunique(), 4)
        self.assertEqual(out.num_candidate_variants.tolist(), [3, 4, 3, 4])
        self.assertEqual(set(out.eligibility_status), {"candidate"})
        self.assertEqual(set(out.config_version), {"v2"})

    def test_multitoken_spacing_offsets(self):
        out = self.detect("🙂 Mọi  người, mọi\tngười")
        self.assertEqual(len(out), 4)  # v2 also has the nested abbreviation người -> ngừi.
        for r in out.itertuples():
            self.assertEqual(r.canonical_text[r.start_char:r.end_char], r.canonical_unit)
        phrases = out[out.canonical_unit.map(lambda s: " ".join(s.lower().split())) == "mọi người"]
        self.assertEqual(len(phrases), 2)
        self.assertEqual(json.loads(phrases.iloc[0].candidate_variants), ["Mn"])

    def test_nfd_normalized_offsets(self):
        text = "ế! không và được"
        nfc = self.detect(text)
        nfd = self.detect(unicodedata.normalize("NFD", text))
        pd.testing.assert_frame_equal(nfc, nfd)
        for r in nfd.itertuples():
            self.assertEqual(r.canonical_text[r.start_char:r.end_char], r.canonical_unit)

    def test_residual_combining_mark_not_split(self):
        self.assertTrue(self.detect("không\u0338").empty)

    def test_capitalization(self):
        out = self.detect("không Không KHÔNG")
        teen = out[out.phenomenon == "teencode"]
        self.assertEqual([json.loads(v)[0] for v in teen.candidate_variants], ["khum", "Khum", "KHUM"])

    def test_empty_missing_schema(self):
        for text in ("", "  ", None, float("nan"), pd.NA):
            with self.subTest(text=text):
                out = self.detect(text)
                self.assertTrue(out.empty)
                self.assertEqual(list(out.columns), CANDIDATE_COLUMNS)

    def test_invalid_inputs(self):
        for patch in ({"source_id": ""}, {"source_id": None}, {"label": 3},
                      {"label": None}, {"label": True}, {"label": "0"},
                      {"canonical_draft": 123}):
            row = {"source_id": "s1", "canonical_draft": "không", "label": 0} | patch
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                detect_mapping_candidates(pd.DataFrame([row]), self.rules)
        with self.assertRaises(ValueError):
            detect_mapping_candidates(pd.DataFrame(), self.rules)

    def test_duplicate_source_ids(self):
        df = pd.DataFrame([{"source_id": "s1", "canonical_draft": "không", "label": 0}] * 2)
        with self.assertRaisesRegex(ValueError, "Duplicate source_id"):
            detect_mapping_candidates(df, self.rules)

    def test_named_labels_preserved(self):
        df = pd.DataFrame([{"source_id": str(i), "canonical_draft": "không", "label": label}
                           for i, label in enumerate(["CLEAN", "OFFENSIVE", "HATE"])])
        self.assertEqual(set(detect_mapping_candidates(df, self.rules).label), set(df.label))

    def test_overlap_retained_including_self_overlap(self):
        rules = [MappingRule("abbreviation", "a a", ("aa",), "span"),
                 MappingRule("abbreviation", "a", ("b",), "token")]
        out = self.detect("a a a", rules)
        self.assertEqual(len(out), 5)
        self.assertEqual(out.position_id.nunique(), 5)
        self.assertEqual(set(out.eligibility_status), {"candidate"})

    def test_deterministic_order_and_ids(self):
        pd.testing.assert_frame_equal(self.detect("không được"), self.detect("không được", self.rules[::-1]))
        df = pd.DataFrame([{"source_id": s, "canonical_draft": "không", "label": 0} for s in ("a", "b")])
        first = detect_mapping_candidates(df, self.rules)
        second = detect_mapping_candidates(df.iloc[::-1], self.rules)
        self.assertEqual(set(first.position_id), set(second.position_id))

    def test_duplicate_rules_rejected(self):
        with self.assertRaises(ValueError):
            self.detect("không", self.rules * 2)

    def test_character_config_rejected(self):
        with self.assertRaisesRegex(ValueError, "character config"):
            load_mapping_rules(ROOT / "configs/perturbations/obfuscation_substitution.yaml")

    def test_invalid_configs(self):
        base = 'version: v1\nstatus: frozen\nphenomenon: teencode\nmappings:\n  không: [khum]\n'
        invalid = [base.replace('frozen', 'pilot'), base.replace('v1', '1'),
                   base.replace('[khum]', 'khum'), base.replace('[khum]', '[khum, KHUM]'),
                   base.replace('[khum]', '[]'), base + '  không: [hong]\n',
                   base + '  KHÔNG: [hong]\n', base.replace('[khum]', '[không]'),
                   base.replace('  không: [khum]', '  không: [1]'), '[]']
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'config.yaml'
            for content in invalid:
                with self.subTest(content=content):
                    path.write_text(content, encoding='utf-8')
                    with self.assertRaises(ValueError):
                        load_mapping_rules(path)

    def test_record_offset_validation(self):
        args = dict(source_id='s', canonical_text='không', label=0, phenomenon='teencode',
                    start_char=0, end_char=99, variants=['khum'], rule_id='r', reason_code='match')
        with self.assertRaises(ValueError):
            make_candidate_record(**args)

    def test_direct_runner_small_fixture(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source, output, counts = [folder / name for name in ('input.csv', 'out.csv', 'counts.csv')]
            pd.DataFrame([{'source_id': '0001', 'canonical_draft': 'không', 'label': 0}]).to_csv(source, index=False)
            proc = subprocess.run([sys.executable, str(ROOT / 'scripts/05_run_eligibility.py'),
                                   '--input', str(source), '--output', str(output),
                                   '--counts-output', str(counts)], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            out = pd.read_csv(output, dtype={'source_id': str})
            self.assertEqual(out.source_id.tolist(), ['0001', '0001'])
            self.assertEqual(len(out), 2)
            self.assertEqual(set(out.eligibility_status), {'candidate'})
            self.assertEqual(pd.read_csv(counts).unique_positions.sum(), 2)
