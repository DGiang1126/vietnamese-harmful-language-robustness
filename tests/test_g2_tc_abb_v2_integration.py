"""Controlled unreleased QA, with optional pinned local evidence integration.

These tests never rewrite a Human workbook, YAML, or historical artifact.
Local evidence is intentionally not bundled into Git. Evidence-dependent tests
skip explicitly when absent; pure policy tests remain usable in a clean clone.
"""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import traceback
from unittest import mock
import unicodedata as U
import unittest

import pandas as pd

from src.eligibility.mapping_detector import load_mapping_rules, detect_mapping_candidates
from src.eligibility.tc_abb_preview import (
    QA_CONTEXT, QA_SCOPE, _adapt, case_pattern, load_tc_abb_resources,
)

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "tmp/g2_resource_rc_integration_v1/rc_candidate_manifest.json"
MANIFEST_SHA = "8a84bbdd58624cca49b345139d65cf76361d27aedd8efef3ddf2187bb94c2494"


def preview(**kwargs):
    options = dict(mode="preview_v2", qa_context=QA_CONTEXT,
                   rc_manifest_path=MANIFEST, rc_manifest_sha256=MANIFEST_SHA)
    options.update(kwargs)
    return load_tc_abb_resources(ROOT, **options)


class PolicyContractTests(unittest.TestCase):
    def test_legacy_default_equals_existing_detector_bytes(self):
        frame = pd.read_csv(ROOT / "tests/fixtures/candidate_pipeline_integration.csv",
                            dtype={"source_id": str})
        legacy = load_tc_abb_resources(ROOT)
        rules = load_mapping_rules(ROOT / "configs/perturbations/teencode.yaml")
        rules += load_mapping_rules(ROOT / "configs/perturbations/abbreviation.yaml")
        actual = legacy.detect(frame)
        expected = detect_mapping_candidates(frame, rules)
        pd.testing.assert_frame_equal(actual, expected)
        self.assertEqual(actual.to_csv(index=False).encode("utf-8"),
                         expected.to_csv(index=False).encode("utf-8"))
        self.assertEqual(legacy.mode, "legacy_v1")

    def test_preview_requires_explicit_qa_context(self):
        with self.assertRaises(ValueError):
            preview(qa_context=None)
        with self.assertRaises(ValueError):
            preview(qa_context="production")

    def test_hash_anchor_is_required(self):
        for value in (None, "", "0" * 64, "bad"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                preview(rc_manifest_sha256=value)

    def test_default_cannot_silently_use_preview_arguments(self):
        with self.assertRaises(ValueError):
            load_tc_abb_resources(ROOT, rc_manifest_path=MANIFEST)

    def test_unknown_and_future_modes_refused(self):
        for value in ("released_v2", "v2", "PREVIEW", ""):
            with self.subTest(mode=value), self.assertRaises(ValueError):
                load_tc_abb_resources(ROOT, mode=value)

    def test_config_override_cannot_bypass_manifest(self):
        with self.assertRaises(ValueError):
            preview(config_paths=["configs/perturbations/teencode.yaml"])

    def test_missing_or_outside_evidence_refused(self):
        for path in ("missing.json", "../outside.json", str(ROOT / MANIFEST)):
            with self.subTest(path=path), self.assertRaises(ValueError):
                preview(rc_manifest_path=path)

    def test_reviewed_lower_title_upper_patterns(self):
        self.assertEqual([_adapt(s, "sg") for s in ("sài gòn", "Sài gòn", "SÀI GÒN")],
                         ["sg", "Sg", "SG"])
        self.assertIsNone(_adapt("Sài Gòn", "sg"))
        self.assertIsNone(_adapt("sÀi gÒn", "sg"))

    def test_nfd_multiword_and_exact_variant_spelling(self):
        self.assertEqual(_adapt(U.normalize("NFD", "Quan hệ"), "qh"), "Qh")
        self.assertEqual(_adapt("Anh em", "A e"), "A e")
        self.assertEqual(_adapt("Mình", "Mk"), "Mk")
        self.assertEqual(_adapt("mình", "mik"), "mik")

    def test_unsupported_unicode_is_pending(self):
        self.assertEqual(case_pattern("İstanbul"), "UPPERCASE" if "İstanbul".isupper()
                         else "TITLECASE")
        self.assertIsNone(_adapt("漢字", "sg"))
        self.assertIsNone(_adapt("sài gòn", "ß"))


@unittest.skipUnless((ROOT / MANIFEST).is_file(), "Pinned local RC evidence unavailable")
class PinnedPreviewIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.resources = preview()

    def test_exact_101_identities_and_provenance(self):
        rc = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))
        pairs = self.resources.identities
        self.assertEqual(len(pairs), 101)
        self.assertEqual(len({p.mapping_id for p in pairs}), 101)
        self.assertEqual(sum(p.phenomenon == "teencode" for p in pairs), 25)
        self.assertEqual(sum(p.phenomenon == "abbreviation" for p in pairs), 76)
        self.assertEqual({p.mapping_id for p in pairs},
                         {p["mapping_id"] for p in rc["mapping_identities"]})
        self.assertTrue(all(p.authority_sha256 and p.authority_reference for p in pairs))
        self.assertIn(("Mình", "Mk"), {(p.canonical, p.variant) for p in pairs})
        self.assertIn(("mình", "mik"), {(p.canonical, p.variant) for p in pairs})
        self.assertIn(("Anh em", "A e"), {(p.canonical, p.variant) for p in pairs})

    def test_excluded_units_and_origins(self):
        rc = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))
        ids = {p.mapping_id for p in self.resources.identities}
        self.assertTrue(ids.isdisjoint(rc["exclusions"]["approved_HOLD"]))
        self.assertEqual(rc["exclusions"]["rejected"], 58)
        self.assertEqual(rc["exclusions"]["uncertain"], 21)
        self.assertEqual(sum(p.origin == "FROZEN_V1" for p in self.resources.identities), 13)

    def test_all_21_mapping_decisions_and_no_fixed_exceptions(self):
        records = self.resources.mapping_decisions
        self.assertEqual(len(records), 21)
        self.assertTrue(all(r["joint_final_decision"] == "DEFAULT_ADAPT" and
                            r["confirmation_status"] == "JOINT_CONFIRMED" for r in records))
        for r in records:
            canonical = r["canonical_exact"]
            for occurrence in (canonical.lower(), canonical[:1].upper() + canonical[1:].lower(),
                               canonical.upper()):
                with self.subTest(identity=r["mapping_identity"], occurrence=occurrence):
                    self.assertIsNotNone(_adapt(occurrence, r["approved_variant_exact"]))

    def test_production_frozen_guard_still_rejects_both_proposals(self):
        for name in ("teencode", "abbreviation"):
            with self.assertRaisesRegex(ValueError, "status=frozen"):
                load_mapping_rules(ROOT / f"tmp/g2_resource_wave1_versioned_proposal_v1/{name}_wave1_proposed_v2.yaml")

    def held_frame(self):
        return pd.DataFrame([{"source_id":h["source_id"], "canonical_draft":h["draft_context_exact"],
                              "label":h["label_exact"]} for h in self.resources.holds])

    def test_five_exact_holds_and_other_positions_same_source(self):
        batch = self.resources.preview(self.held_frame())
        expected = {h["occurrence_id"] for h in self.resources.holds}
        held = [r for r in batch.positions if r["position_id"] in expected]
        self.assertEqual(len(held), 5)
        self.assertTrue(all(r["emitted_surface_count"] == 0 and r["human_hold_reference"] for r in held))
        for sid in ("test_001027", "test_002361", "test_002806", "test_003675"):
            self.assertTrue(any(r["source_id"] == sid and r["phenomenon"] == "abbreviation"
                                and r["emitted_surface_count"] for r in batch.positions))

    def test_injected_candidate_variants_cannot_bypass_hold(self):
        batch = self.resources.preview(self.held_frame())
        rows = batch.matched_candidates.set_index("position_id")
        for hold in self.resources.holds:
            row = rows.loc[hold["occurrence_id"]].to_dict()
            row["position_id"] = hold["occurrence_id"]
            row["candidate_variants"] = '["SG", "FORGED"]'
            result = self.resources.generate_at_position(hold["source_id"], hold["label_exact"],
                                                         hold["draft_context_exact"], row)
            self.assertEqual(result["surfaces"], [])

    def test_source_and_label_drift_fail_even_if_no_matches(self):
        frame = self.held_frame()
        frame.loc[0, "canonical_draft"] = "zzz"
        with self.assertRaisesRegex(ValueError, "evidence drift"):
            self.resources.preview(frame)
        frame = self.held_frame()
        frame.loc[0, "label"] = "HATE" if frame.loc[0,"label"] != "HATE" else "CLEAN"
        with self.assertRaisesRegex(ValueError, "evidence drift"):
            self.resources.preview(frame)

    def test_returned_hold_copies_cannot_mutate_gate(self):
        holds = self.resources.holds
        holds[0]["joint_final_decision"] = "ALLOW"
        self.assertEqual(self.resources.holds[0]["joint_final_decision"], "HOLD_CASE_ONLY")

    def test_original_nfd_offsets_bytes_and_outside_span_unchanged(self):
        text = U.normalize("NFD", "🙂 Quan hệ, mình và Anh em!")
        frame = pd.DataFrame([{"source_id":"unicode", "canonical_draft":text, "label":"CLEAN"}])
        before = frame.copy(deep=True)
        batch = self.resources.preview(frame)
        pd.testing.assert_frame_equal(frame, before)
        self.assertTrue(batch.positions)
        for row in batch.positions:
            start, end = row["input_start_char"], row["input_end_char"]
            self.assertEqual(row["input_start_byte_utf8"], len(text[:start].encode("utf-8")))
            self.assertEqual(row["input_end_byte_utf8"], len(text[:end].encode("utf-8")))
            for surface in row["surfaces"]:
                self.assertEqual(surface["derived_sentence"][:start], text[:start])
                self.assertEqual(surface["derived_sentence"][start+len(surface["surface"]):], text[end:])
                self.assertEqual(surface["contextual_status"], "NOT_HUMAN_VALIDATED")
            self.assertEqual(row["scope"], QA_SCOPE)
            self.assertFalse(row["official_human_validation"])

    def test_mixed_word_title_is_pending_not_blanket_mapping_rejection(self):
        frame = pd.DataFrame([{"source_id":"case", "canonical_draft":"Sài Gòn; sài gòn; Sài gòn; SÀI GÒN", "label":0}])
        batch = self.resources.preview(frame)
        rows = [r for r in batch.positions if r["phenomenon"] == "abbreviation"]
        self.assertEqual(len(rows), 4)
        self.assertEqual([r["emitted_surface_count"] for r in rows], [0,1,1,1])
        self.assertEqual([r["surfaces"][0]["surface"] for r in rows[1:]], ["sg","Sg","SG"])

    def test_unknown_version_status_and_bad_provenance_refused(self):
        original = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))
        cases = [
            ("invalid_candidate_status", lambda m:m.update(candidate_status="released"),
             "Unsupported RC contract"),
            ("unknown_schema_version", lambda m:m.update(schema_version="unknown"),
             "Unsupported RC contract"),
            ("unknown_candidate_version", lambda m:m["candidates"][0].update(version="v99"),
             "Unknown candidate version/status"),
            ("invalid_candidate_resource_status", lambda m:m["candidates"][0].update(status="frozen"),
             "Unknown candidate version/status"),
            ("malformed_lexical_authority_sha256",
             lambda m:m["mapping_identities"][0].update(authority_sha256="bad"),
             "Malformed lexical provenance"),
        ]
        fixture_root = (ROOT / "tmp/g2_tc_abb_v2_negative_test_remediation_v1/mutated_manifests").resolve()
        self.assertTrue(fixture_root.is_relative_to(ROOT.resolve()))
        fixture_root.mkdir(parents=True, exist_ok=True)
        implementation_path = (ROOT / "src/eligibility/tc_abb_preview.py").resolve()
        real_preview, real_loader = preview, load_tc_abb_resources
        self.malformed_manifest_case_evidence = []
        for case_name, change, expected_guard in cases:
            with self.subTest(case=case_name):
                with tempfile.TemporaryDirectory(prefix=case_name + "_", dir=fixture_root) as directory:
                    manifest = copy.deepcopy(original)
                    change(manifest)
                    path = Path(directory) / "invalid_manifest.json"
                    self.assertTrue(path.parent.resolve().is_relative_to(fixture_root))
                    path.write_text(json.dumps(manifest,ensure_ascii=False),encoding="utf-8")
                    # Preparation must never satisfy the expected rejection.
                    relative_manifest_path = path.resolve().relative_to(ROOT.resolve()).as_posix()
                    manifest_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
                    error_trace = []
                    # wraps observes calls without bypassing any real validation.
                    with mock.patch(__name__ + ".preview", wraps=real_preview) as preview_call, \
                         mock.patch(__name__ + ".load_tc_abb_resources", wraps=real_loader) as loader_call:
                        with self.assertRaisesRegex(ValueError, "^" + expected_guard + "$") as rejection:
                            try:
                                preview(rc_manifest_path=relative_manifest_path,
                                        rc_manifest_sha256=manifest_sha256)
                            except ValueError as error:
                                error_trace = traceback.extract_tb(error.__traceback__)
                                raise
                        preview_call.assert_called_once_with(
                            rc_manifest_path=relative_manifest_path,
                            rc_manifest_sha256=manifest_sha256)
                        loader_call.assert_called_once_with(
                            ROOT, mode="preview_v2", qa_context=QA_CONTEXT,
                            rc_manifest_path=relative_manifest_path,
                            rc_manifest_sha256=manifest_sha256)
                    real_frames = [f for f in error_trace
                                   if Path(f.filename).resolve() == implementation_path]
                    self.assertTrue(any(f.name == "preview" and
                                        Path(f.filename).resolve() == Path(__file__).resolve()
                                        for f in error_trace))
                    self.assertTrue(any(f.name == "load_tc_abb_resources" for f in real_frames))
                    self.assertTrue(real_frames)
                    self.assertEqual(real_frames[-1].name, "_require")
                    evidence = {
                        "case": case_name, "preview_calls": preview_call.call_count,
                        "real_loader_calls": loader_call.call_count,
                        "expected_guard": expected_guard, "actual_error": str(rejection.exception),
                        "exception_type": type(rejection.exception).__name__,
                        "relative_manifest_path": relative_manifest_path,
                        "manifest_sha256": manifest_sha256,
                        "guard_implementation_file": str(implementation_path),
                        "traceback": [{"file":f.filename, "line":f.lineno,
                                       "function":f.name, "source":f.line} for f in error_trace],
                    }
                self.assertFalse(Path(directory).exists())
                evidence["fixture_directory_removed"] = True
                self.malformed_manifest_case_evidence.append(evidence)
                print("G2_NEGATIVE_CASE_EVIDENCE=" + json.dumps(evidence,ensure_ascii=False), flush=True)
        self.assertEqual(len(self.malformed_manifest_case_evidence), 5)

    def test_all_101_pair_case_outputs_match_pinned_prototype(self):
        path = ROOT / "tmp/g2_case_aware_policy_v2_qa/case_policy_prototype.py"
        spec = importlib.util.spec_from_file_location("qa_comparison_prototype", path)
        module = importlib.util.module_from_spec(spec)
        import sys
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        for pair in self.resources.identities:
            canonical = pair.yaml_group
            for occurrence in (canonical.lower(), canonical.capitalize(), canonical.upper()):
                for text in (occurrence, U.normalize("NFD", occurrence)):
                    with self.subTest(identity=pair.mapping_id, occurrence=text):
                        self.assertEqual(_adapt(text, pair.variant),
                                         module.adapt_case(text, pair.variant)["surface"])

    def test_missing_decision_authority_pin_fails_closed(self):
        import src.eligibility.tc_abb_preview as implementation
        original = implementation._json
        def decode(path):
            obj = original(path)
            if path.name == "rc_candidate_manifest.json":
                obj["immutable_input_pins"] = [p for p in obj["immutable_input_pins"]
                                               if "CORRECTED_v2.xlsx" not in p["path"]]
            return obj
        with mock.patch.object(implementation, "_json", side_effect=decode):
            with self.assertRaisesRegex(ValueError, "authority pin"):
                preview()

    def test_overridden_position_identity_or_reference_refused(self):
        batch = self.resources.preview(pd.DataFrame([
            {"source_id":"override", "canonical_draft":"mình!", "label":0}]))
        row = batch.matched_candidates.iloc[0].to_dict()
        for field, value in (("position_id", "FORGED"), ("canonical_unit", "other"),
                             ("label", 2), ("source_id", "other")):
            candidate = dict(row, **{field:value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.resources.generate_at_position("override",0,"mình!",candidate)

    def test_special_token_exclusions_remain_in_preview(self):
        frame = pd.DataFrame([{"source_id":"special", "canonical_draft":
                              "@mình #Mình https://x/mình mìnhx mình", "label":0}])
        batch = self.resources.preview(frame)
        self.assertEqual(len(batch.positions),2)
        self.assertEqual({r["phenomenon"] for r in batch.positions}, {"teencode","abbreviation"})
        expected_start = frame.iloc[0].canonical_draft.rfind("mình")
        self.assertTrue(all(r["start_char"] == expected_start for r in batch.positions))


if __name__ == "__main__":
    unittest.main()
